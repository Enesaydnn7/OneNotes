import 'dart:convert';

import 'package:crypto/crypto.dart';
import 'package:flutter_test/flutter_test.dart';
import 'package:http/http.dart' as http;
import 'package:http/testing.dart';
import 'package:onenotes/api_client.dart';

void main() {
  test('kurum girişi doğrulayıcının özetini gönderir, bağlantıdaki kodu oturuma çevirir', () async {
    final sent = <Map>[];
    final client = MockClient((request) async {
      if (request.url.path == '/api/v1/mobile/health') {
        return http.Response(jsonEncode({'sso': ['microsoft']}), 200);
      }
      expect(request.url.path, '/api/v1/mobile/auth/sso/mobile');
      sent.add(jsonDecode(request.body) as Map);
      return http.Response(
        jsonEncode({
          'access_token': 'tok',
          'user': {'username': 'enes.aydin1@mlpcare.com', 'role': 'doctor'},
        }),
        200,
      );
    });
    final kurum = KurumGirisi('https://comed.onenotes.ai/', client: client);
    expect(await kurum.acik(), isTrue);

    final url = kurum.girisAdresi();
    expect(url.path, '/auth/microsoft/start');
    expect(url.queryParameters['next'], '/mobile');
    // Sunucudan sonuç çekmek için istek kimliği artık yok.
    expect(url.queryParameters.containsKey('app_request'), isFalse);
    final challenge = base64Url
        .encode(sha256.convert(utf8.encode(kurum.verifier)).bytes)
        .replaceAll('=', '');
    expect(url.queryParameters['app_challenge'], challenge);
    expect(url.toString(), isNot(contains(kurum.verifier)));

    final session = await kurum.koduTakasEt('onenotes://giris-tamam?code=tek-kullanimlik-kod');
    expect(session.username, 'enes.aydin1@mlpcare.com');
    expect(session.token, 'tok');
    expect(sent.single, {'code': 'tek-kullanimlik-kod', 'verifier': kurum.verifier});
  });

  test('kodsuz bağlantı ve sunucu hatası mesaj olarak döner', () async {
    final client = MockClient((_) async => http.Response.bytes(utf8.encode(jsonEncode({'detail': 'Hesabınız kullanılamıyor.'})), 401));
    final kurum = KurumGirisi('https://comed.onenotes.ai', client: client);
    expect(await kurum.acik(), isFalse);
    await expectLater(kurum.koduTakasEt('onenotes://giris-tamam'), throwsA(isA<ApiException>()));
    await expectLater(kurum.koduTakasEt('onenotes://giris-tamam?code=x'), throwsA(isA<ApiException>()));
  });
}
