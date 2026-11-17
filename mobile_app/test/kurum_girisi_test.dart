import 'dart:convert';

import 'package:crypto/crypto.dart';
import 'package:flutter_test/flutter_test.dart';
import 'package:http/http.dart' as http;
import 'package:http/testing.dart';
import 'package:onenotes/api_client.dart';

void main() {
  test('kurum girişi doğrulayıcının özetini gönderir, sonucu bir kez alır', () async {
    var collected = 0;
    final client = MockClient((request) async {
      if (request.url.path == '/api/v1/mobile/health') {
        return http.Response(jsonEncode({'sso': ['microsoft']}), 200);
      }
      final body = jsonDecode(request.body) as Map;
      collected++;
      if (collected == 1) return http.Response(jsonEncode({'status': 'pending'}), 202);
      return http.Response(
        jsonEncode({
          'access_token': 'tok',
          'user': {'username': body['request_id'] == null ? '' : 'enes.aydin1@mlpcare.com', 'role': 'doctor'},
        }),
        200,
      );
    });
    final kurum = KurumGirisi('https://comed.onenotes.ai/', client: client);
    expect(await kurum.acik(), isTrue);

    final url = kurum.girisAdresi();
    expect(url.path, '/auth/microsoft/start');
    expect(url.queryParameters['next'], '/mobile');
    expect(url.queryParameters['app_request'], kurum.requestId);
    final challenge = base64Url
        .encode(sha256.convert(utf8.encode(kurum.verifier)).bytes)
        .replaceAll('=', '');
    expect(url.queryParameters['app_challenge'], challenge);
    expect(url.toString(), isNot(contains(kurum.verifier)));

    expect(await kurum.sonucuAl(), isNull);
    final session = await kurum.sonucuAl();
    expect(session!.username, 'enes.aydin1@mlpcare.com');
    expect(session.token, 'tok');
  });

  test('sunucu hata verirse mesajı gösterir', () async {
    final client = MockClient((_) async => http.Response.bytes(utf8.encode(jsonEncode({'detail': 'Hesabınız kullanılamıyor.'})), 401));
    final kurum = KurumGirisi('https://comed.onenotes.ai', client: client);
    expect(await kurum.acik(), isFalse);
    await expectLater(kurum.sonucuAl(), throwsA(isA<ApiException>()));
  });
}
