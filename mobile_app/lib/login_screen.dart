import 'dart:async';

import 'package:flutter/material.dart';
import 'package:flutter/services.dart';
import 'package:url_launcher/url_launcher.dart';

import 'api_client.dart';
import 'models.dart';
import 'theme.dart';

/// Hasta doğum tarihini elle yazarken noktaları otomatik ekler:
/// `25082002` → `25.08.2002`. Takvimden seçmek hâlâ mümkün, zorunlu değil.
class _BirthDateInputFormatter extends TextInputFormatter {
  @override
  TextEditingValue formatEditUpdate(
    TextEditingValue oldValue,
    TextEditingValue newValue,
  ) {
    final digits = newValue.text.replaceAll(RegExp(r'\D'), '');
    final buffer = StringBuffer();
    for (var i = 0; i < digits.length && i < 8; i++) {
      if (i == 2 || i == 4) buffer.write('.');
      buffer.write(digits[i]);
    }
    final text = buffer.toString();
    return TextEditingValue(
      text: text,
      selection: TextSelection.collapsed(offset: text.length),
    );
  }
}

/// Hem elle yazılan hem takvimden seçilen değeri doğrular.
String? _validateBirthDate(String? value) {
  final digits = (value ?? '').replaceAll(RegExp(r'\D'), '');
  if (digits.isEmpty) return 'Doğum tarihinizi girin.';
  if (digits.length != 8) return 'Tarihi GG.AA.YYYY olarak girin.';
  final day = int.parse(digits.substring(0, 2));
  final month = int.parse(digits.substring(2, 4));
  final year = int.parse(digits.substring(4));
  if (month < 1 || month > 12) return 'Ay 01-12 arasında olmalı.';
  final now = DateTime.now();
  if (year < 1900 || year > now.year) return 'Yıl geçerli değil.';
  final parsed = DateTime(year, month, day);
  // Taşan günleri yakala: 31.02.2002 → DateTime 03.03'e kayar.
  if (parsed.day != day || parsed.month != month || parsed.year != year) {
    return 'Böyle bir tarih yok.';
  }
  if (parsed.isAfter(now)) return 'Doğum tarihi gelecekte olamaz.';
  return null;
}

class LoginScreen extends StatefulWidget {
  const LoginScreen({super.key, required this.api, required this.onLoggedIn});

  final OneNotesApi api;
  final ValueChanged<UserSession> onLoggedIn;

  @override
  State<LoginScreen> createState() => _LoginScreenState();
}

class _LoginScreenState extends State<LoginScreen> with WidgetsBindingObserver {
  final _formKey = GlobalKey<FormState>();
  final _username = TextEditingController();
  final _password = TextEditingController();
  final _tckn = TextEditingController();
  final _birthDate = TextEditingController();
  final _otp = TextEditingController();
  var _busy = false;
  var _obscure = true;
  var _selectedRole = 'doctor';
  PatientOtpChallenge? _challenge;
  String? _error;
  // Kurum hesabıyla giriş (Microsoft), RAI Health'teki gibi: doktor önce
  // kullanıcı adını/e-postasını yazar; kurum e-postasıysa Microsoft uygulama
  // içinde açılır, değilse şifre sorulur. Sahte istemcide (testler) doğrudan şifre.
  var _parolaGerekli = false;
  // Kurumsal (LDAP) hastane: şifre kutusu "Hastane şifreniz" olur.
  var _hastaneSifresi = false;
  KurumGirisi? _kurum;
  Timer? _kurumTimer;
  DateTime? _kurumBitis;

  String? get _baseUrl {
    final api = widget.api;
    return api is ApiClient ? api.baseUrl : null;
  }

  @override
  void initState() {
    super.initState();
    WidgetsBinding.instance.addObserver(this);
    _girisKanali.setMethodCallHandler((call) async {
      if (call.method == 'baglanti' && call.arguments is String) {
        await _kurumBaglantisi(call.arguments as String);
      }
    });
    _parolaGerekli = _baseUrl == null;
  }

  // Microsoft girişi bitince sayfa onenotes://giris-tamam?code=... açar; Android
  // (MainActivity) bağlantıyı bu kanaldan verir.
  static const _girisKanali = MethodChannel('onenotes/giris');

  @override
  void didChangeAppLifecycleState(AppLifecycleState state) {
    // Bağlantı uygulama arka plandayken geldiyse dönüşte bekleyeni al.
    if (state == AppLifecycleState.resumed && _kurum != null) _bekleyeniAl();
  }

  Future<void> _bekleyeniAl() async {
    try {
      final link = await _girisKanali.invokeMethod<String>('bekleyenBaglanti');
      if (link != null) await _kurumBaglantisi(link);
    } catch (_) {
      // Kanal yoksa (iOS/test) bağlantı yalnız "baglanti" çağrısıyla gelir.
    }
  }

  Future<void> _kurumGirisi(String hint) async {
    final base = _baseUrl;
    if (base == null) return;
    final kurum = KurumGirisi(base);
    setState(() {
      _error = null;
      _kurum = kurum;
      _kurumBitis = DateTime.now().add(const Duration(minutes: 5));
    });
    // Microsoft sayfası uygulamanın içinde açılır (Android Custom Tab / iOS Safari görünümü).
    final acildi = await launchUrl(kurum.girisAdresi(hint), mode: LaunchMode.inAppBrowserView);
    if (!acildi) {
      _kurumBirak('Tarayıcı açılamadı.');
      return;
    }
    _kurumTimer?.cancel();
    _kurumTimer = Timer(const Duration(minutes: 5), () {
      if (_kurum == kurum) _kurumBirak('Giriş süresi doldu. Yeniden deneyin.');
    });
  }

  Future<void> _kurumBaglantisi(String link) async {
    final kurum = _kurum;
    // Uygulamanın başlatmadığı girişin bağlantısı yok sayılır.
    if (kurum == null) return;
    if (_kurumBitis != null && DateTime.now().isAfter(_kurumBitis!)) {
      _kurumBirak('Giriş süresi doldu. Yeniden deneyin.');
      return;
    }
    try {
      final session = await kurum.koduTakasEt(link);
      if (_kurum != kurum) return;
      _kurumBirak(null);
      try {
        await closeInAppWebView();
      } catch (_) {
        // Tarayıcı görünümü zaten kapandıysa sorun değil.
      }
      widget.onLoggedIn(session);
    } on ApiException catch (error) {
      _kurumBirak(error.message);
    } catch (_) {
      _kurumBirak('Bağlantı kurulamadı. Yeniden deneyin.');
    }
  }

  void _kurumBirak(String? hata) {
    _kurumTimer?.cancel();
    _kurumTimer = null;
    if (!mounted) return;
    setState(() {
      _kurum = null;
      _error = hata;
    });
  }

  @override
  void dispose() {
    WidgetsBinding.instance.removeObserver(this);
    _girisKanali.setMethodCallHandler(null);
    _kurumTimer?.cancel();
    _username.dispose();
    _password.dispose();
    _tckn.dispose();
    _birthDate.dispose();
    _otp.dispose();
    super.dispose();
  }

  Future<void> _pickBirthDate() async {
    final value = await showDatePicker(
      context: context,
      firstDate: DateTime(1900),
      lastDate: DateTime.now(),
      initialDate: DateTime(1990),
      helpText: 'Doğum tarihini seçin',
    );
    if (value != null) {
      _birthDate.text =
          '${value.day.toString().padLeft(2, '0')}.${value.month.toString().padLeft(2, '0')}.${value.year}';
    }
  }

  Future<void> _submit() async {
    if (!_formKey.currentState!.validate()) return;
    setState(() {
      _busy = true;
      _error = null;
    });
    try {
      if (_selectedRole == 'patient') {
        if (_challenge == null) {
          final challenge = await widget.api.startPatientOtp(
            _tckn.text.trim(),
            _birthDate.text.trim(),
          );
          if (mounted) setState(() => _challenge = challenge);
        } else {
          final session = await widget.api.verifyPatientOtp(
            _challenge!.challengeId,
            _otp.text.trim(),
          );
          widget.onLoggedIn(session);
        }
      } else if (!_parolaGerekli) {
        // Önce nasıl gireceğine bak: kurum e-postası mı, OneNotes şifresi mi?
        final kurum = KurumGirisi(_baseUrl!);
        final yontem = await kurum.yontem(_username.text.trim());
        if (yontem == 'microsoft') {
          await _kurumGirisi(_username.text.trim());
        } else if (mounted) {
          setState(() {
            _parolaGerekli = true;
            _hastaneSifresi = yontem == 'ldap';
          });
        }
      } else {
        final session = await widget.api.login(
          _username.text.trim(),
          _password.text,
          requestedRole: 'doctor',
        );
        if (session.role != 'doctor') {
          throw const ApiException('Seçilen giriş türü bu hesapla eşleşmiyor.');
        }
        widget.onLoggedIn(session);
      }
    } catch (error) {
      if (mounted) setState(() => _error = error.toString());
    } finally {
      if (mounted) setState(() => _busy = false);
    }
  }

  void _selectRole(String role) {
    setState(() {
      _selectedRole = role;
      _challenge = null;
      _error = null;
      _otp.clear();
    });
  }

  @override
  Widget build(BuildContext context) {
    final patient = _selectedRole == 'patient';
    return Scaffold(
      body: SafeArea(
        child: Center(
          child: SingleChildScrollView(
            padding: const EdgeInsets.all(24),
            child: ConstrainedBox(
              constraints: const BoxConstraints(maxWidth: 460),
              child: Card(
                child: Padding(
                  padding: const EdgeInsets.all(28),
                  child: Form(
                    key: _formKey,
                    child: Column(
                      crossAxisAlignment: CrossAxisAlignment.stretch,
                      children: [
                        const Align(
                          child: ClipRRect(
                            borderRadius: BorderRadius.all(Radius.circular(18)),
                            child: Image(
                              image: AssetImage('assets/onenotes-logo.png'),
                              width: 68,
                              height: 68,
                            ),
                          ),
                        ),
                        const SizedBox(height: 18),
                        Text(
                          'OneNotes',
                          textAlign: TextAlign.center,
                          style: Theme.of(context).textTheme.headlineMedium?.copyWith(fontWeight: FontWeight.w800),
                        ),
                        const SizedBox(height: 6),
                        Text(
                          patient
                              ? 'T.C. kimlik numaranız ve doğum tarihinizle\nrandevularınıza güvenle ulaşın.'
                              : 'Yüz yüze görüşmeyi kaydedin,\nAI epikrizi güvenle hazırlayın.',
                          textAlign: TextAlign.center,
                          style: const TextStyle(color: Color(0xFF5C5C57), height: 1.45),
                        ),
                        const SizedBox(height: 24),
                        SegmentedButton<String>(
                          key: const Key('loginRoleSelector'),
                          segments: const [
                            ButtonSegment(value: 'doctor', icon: Icon(Icons.medical_services_outlined), label: Text('Doktor')),
                            ButtonSegment(value: 'patient', icon: Icon(Icons.person_outline_rounded), label: Text('Hasta')),
                          ],
                          selected: {_selectedRole},
                          onSelectionChanged: _busy ? null : (selection) => _selectRole(selection.first),
                          showSelectedIcon: false,
                        ),
                        const SizedBox(height: 22),
                        if (!patient && _kurum != null) ...[
                          const Text(
                            'Microsoft sayfasında kurum hesabınızla girin.\nGiriş bitince kendiliğinden devam eder.',
                            textAlign: TextAlign.center,
                            style: TextStyle(color: Color(0xFF5C5C57), height: 1.45),
                          ),
                          const SizedBox(height: 8),
                          const Center(child: SizedBox.square(dimension: 22, child: CircularProgressIndicator(strokeWidth: 2))),
                          TextButton(onPressed: () => _kurumBirak(null), child: const Text('Vazgeç')),
                          const SizedBox(height: 8),
                        ],
                        if (!patient) ...[
                          TextFormField(
                            key: const Key('usernameField'),
                            controller: _username,
                            textInputAction: _parolaGerekli ? TextInputAction.next : TextInputAction.go,
                            keyboardType: TextInputType.emailAddress,
                            autocorrect: false,
                            onChanged: (_) {
                              if (_baseUrl != null && _parolaGerekli) setState(() => _parolaGerekli = false);
                            },
                            onFieldSubmitted: (_) => _busy || _parolaGerekli ? null : _submit(),
                            decoration: const InputDecoration(
                              labelText: 'E-posta',
                              hintText: 'ad.soyad@hastane.com',
                              helperText: 'Kurum e-postanızla girin; hastanenizin giriş sayfası açılır.',
                              prefixIcon: Icon(Icons.person_outline_rounded),
                            ),
                            validator: (value) => (value ?? '').trim().isEmpty ? 'E-posta adresinizi girin.' : null,
                          ),
                          if (_parolaGerekli) ...[
                          const SizedBox(height: 14),
                          TextFormField(
                            key: const Key('passwordField'),
                            controller: _password,
                            obscureText: _obscure,
                            onFieldSubmitted: (_) => _busy ? null : _submit(),
                            decoration: InputDecoration(
                              labelText: _hastaneSifresi ? 'Hastane şifreniz' : 'Şifre',
                              helperText: _hastaneSifresi
                                  ? 'Hastanede bilgisayara girerken kullandığınız şifre. OneNotes saklamaz.'
                                  : null,
                              helperMaxLines: 2,
                              prefixIcon: const Icon(Icons.lock_outline_rounded),
                              suffixIcon: IconButton(
                                onPressed: () => setState(() => _obscure = !_obscure),
                                icon: Icon(_obscure ? Icons.visibility_outlined : Icons.visibility_off_outlined),
                              ),
                            ),
                            validator: (value) => (value ?? '').isEmpty ? 'Şifrenizi girin.' : null,
                          ),
                          ],
                        ] else if (_challenge == null) ...[
                          TextFormField(
                            key: const Key('patientTcknField'),
                            controller: _tckn,
                            keyboardType: TextInputType.number,
                            inputFormatters: [FilteringTextInputFormatter.digitsOnly, LengthLimitingTextInputFormatter(11)],
                            decoration: const InputDecoration(
                              labelText: 'T.C. kimlik numarası',
                              prefixIcon: Icon(Icons.badge_outlined),
                            ),
                            validator: (value) => (value ?? '').length == 11 ? null : '11 haneli T.C. kimlik numaranızı girin.',
                          ),
                          const SizedBox(height: 14),
                          TextFormField(
                            key: const Key('patientBirthDateField'),
                            controller: _birthDate,
                            keyboardType: TextInputType.number,
                            // Takvim zorunlu degil: 25082002 yazmak yeterli,
                            // noktalar otomatik eklenir.
                            inputFormatters: [
                              FilteringTextInputFormatter.digitsOnly,
                              LengthLimitingTextInputFormatter(8),
                              _BirthDateInputFormatter(),
                            ],
                            decoration: InputDecoration(
                              labelText: 'Doğum tarihi',
                              hintText: 'GG.AA.YYYY',
                              helperText: 'Elle yazabilir ya da takvimden seçebilirsiniz.',
                              prefixIcon: const Icon(Icons.calendar_month_outlined),
                              suffixIcon: IconButton(
                                onPressed: _pickBirthDate,
                                tooltip: 'Takvimden seç',
                                icon: const Icon(Icons.edit_calendar_outlined),
                              ),
                            ),
                            validator: _validateBirthDate,
                          ),
                        ] else ...[
                          Text(
                            '6 haneli doğrulama kodu ${_challenge!.phoneMasked} numaralı telefona gönderildi.',
                            textAlign: TextAlign.center,
                            style: const TextStyle(color: Color(0xFF5C5C57), height: 1.45),
                          ),
                          if (_challenge!.testMode)
                            const Padding(
                              padding: EdgeInsets.only(top: 8),
                              child: Text('Test ortamı kodu: 000000', textAlign: TextAlign.center, style: TextStyle(color: onenotesTeal, fontWeight: FontWeight.w700)),
                            ),
                          const SizedBox(height: 14),
                          TextFormField(
                            key: const Key('patientOtpField'),
                            controller: _otp,
                            autofocus: true,
                            keyboardType: TextInputType.number,
                            textAlign: TextAlign.center,
                            inputFormatters: [FilteringTextInputFormatter.digitsOnly, LengthLimitingTextInputFormatter(6)],
                            decoration: const InputDecoration(labelText: 'SMS doğrulama kodu', prefixIcon: Icon(Icons.sms_outlined)),
                            validator: (value) => (value ?? '').length == 6 ? null : '6 haneli kodu girin.',
                            onFieldSubmitted: (_) => _busy ? null : _submit(),
                          ),
                          TextButton(
                            onPressed: _busy ? null : () => setState(() { _challenge = null; _otp.clear(); }),
                            child: const Text('Kimlik bilgilerine dön'),
                          ),
                        ],
                        if (_error != null) ...[
                          const SizedBox(height: 14),
                          Text(_error!, textAlign: TextAlign.center, style: TextStyle(color: Theme.of(context).colorScheme.error)),
                        ],
                        const SizedBox(height: 20),
                        FilledButton.icon(
                          key: const Key('loginButton'),
                          onPressed: _busy ? null : _submit,
                          icon: _busy
                              ? const SizedBox.square(dimension: 20, child: CircularProgressIndicator(strokeWidth: 2, color: Colors.white))
                              : Icon(patient && _challenge == null ? Icons.sms_outlined : Icons.login_rounded),
                          label: Text(_busy ? 'Bağlanıyor…' : patient && _challenge == null ? 'SMS kodu gönder' : 'Giriş yap'),
                        ),
                        const SizedBox(height: 18),
                        const Text('OneNotes · v4.5.0', textAlign: TextAlign.center, style: TextStyle(fontSize: 12, color: Color(0xFF8A8A84))),
                      ],
                    ),
                  ),
                ),
              ),
            ),
          ),
        ),
      ),
    );
  }
}
