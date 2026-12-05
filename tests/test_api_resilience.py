import unittest
import json

from api_resilience import call_with_retry, is_transient_error, public_error_message


class ApiResilienceTests(unittest.TestCase):
    def test_transient_error_is_retried(self):
        calls = []

        def operation():
            calls.append(1)
            if len(calls) < 3:
                raise RuntimeError("503 Service Unavailable")
            return "tamam"

        result = call_with_retry(operation, attempts=3, sleep=lambda _: None)
        self.assertEqual(result, "tamam")
        self.assertEqual(len(calls), 3)

    def test_permanent_error_is_not_retried(self):
        calls = []

        def operation():
            calls.append(1)
            raise ValueError("geçersiz istek")

        with self.assertRaises(ValueError):
            call_with_retry(operation, attempts=3, sleep=lambda _: None)
        self.assertEqual(len(calls), 1)

    def test_quota_message_is_user_friendly(self):
        exc = RuntimeError("429 Resource exhausted: quota exceeded")
        self.assertTrue(is_transient_error(exc))
        self.assertIn("kota", public_error_message(exc).lower())

    def test_malformed_json_is_retried(self):
        calls = []

        def operation():
            calls.append(1)
            if len(calls) == 1:
                return json.loads("{bozuk json")
            return {"rapor": "tamam"}

        result = call_with_retry(operation, attempts=2, sleep=lambda _: None)
        self.assertEqual(result["rapor"], "tamam")
        self.assertEqual(len(calls), 2)

    def test_safe_audio_validation_error_is_shown(self):
        exc = ValueError("Ses dosyası okunamadı veya dönüştürülemedi.")
        self.assertEqual(public_error_message(exc), str(exc))

    def test_empty_result_after_both_stt_models_is_shown(self):
        exc = ValueError("İki farklı OpenAI ses modeli de konuşma bulamadı.")
        # Mesaj gösterilir ama servis adı olmadan (5 Aralık).
        shown = public_error_message(exc)
        self.assertIn("konuşma bulamadı", shown)
        self.assertNotIn("OpenAI", shown)

    def test_no_ai_vendor_name_ever_reaches_the_user(self):
        """5 Aralık: doktor ve eklenti hata mesajında hiçbir yapay zekâ servisinin adını görmez."""
        vendor = r"(?i)openai|gemini|gpt|google|elevenlabs|anthropic|claude|whisper"
        samples = [
            ValueError("Farklı OpenAI ses modeli denenemedi"),
            ValueError("Ses metne dökülemedi: gpt-4o-transcribe-diarize boş döndü"),
            RuntimeError("Error code: 503 - OpenAI service unavailable"),
            RuntimeError("google.genai.errors.ServerError: 500 INTERNAL gemini-2.5-flash"),
            RuntimeError("Anthropic API: claude-opus overloaded"),
            ConnectionRefusedError("[Errno 111] Connection refused api.openai.com"),
            PermissionError("permission denied for generativelanguage.googleapis.com"),
        ]
        for exc in samples:
            for islem in ("analiz", "ses"):
                with self.subTest(exc=str(exc), islem=islem):
                    self.assertNotRegex(public_error_message(exc, islem), vendor)

    def test_transcription_failure_is_named_as_audio_not_analysis(self):
        msg = public_error_message(ConnectionRefusedError("refused"), islem="ses")
        self.assertIn("Ses metne dökülemedi", msg)
        self.assertNotIn("Analiz", msg)


if __name__ == "__main__":
    unittest.main()
