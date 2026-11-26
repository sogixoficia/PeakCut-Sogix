"""P01: seleção gratuita orientada a fala, com fallback seguro."""
import unittest
from unittest.mock import patch
import numpy as np
from studio import brain


def speech(start, text):
    words = text.split()
    return [{"s": start + i * .45, "e": start + i * .45 + .34, "w": w} for i, w in enumerate(words)]


class OfflineSelectionTests(unittest.TestCase):
    def test_selects_coherent_speech_over_loud_noise(self):
        words = speech(2, "Obrigado por assistir ao canal se inscreva e ative o sininho agora")
        words += speech(75, "O resultado foi surpreendente porque o chip funciona sem a placa de video e agora podemos explicar como o sistema processa tudo sem GPU e com baixo consumo de energia")
        db = np.zeros(180)
        db[2:15] = 20
        with patch.object(brain, "ask_ai", side_effect=RuntimeError("sem chave")):
            clips, meta = brain.find_clips(words, db, 180, max_clips=1, min_len=15, max_len=45, log=lambda _:None)
        self.assertEqual(len(clips), 1)
        self.assertGreater(clips[0]["start"], 60)
        self.assertEqual(clips[0]["hook"], "")
        self.assertIn("local", meta["note"].lower())

    def test_keeps_old_fallback_when_speech_is_insufficient(self):
        words = speech(4, "Olha isso agora") + speech(35, "Veja o resultado")
        db = np.zeros(70)
        db[35:40] = 5
        with patch.object(brain, "ask_ai", side_effect=RuntimeError("sem chave")):
            clips, meta = brain.find_clips(words, db, 70, max_clips=1, min_len=10, max_len=25, log=lambda _:None)
        self.assertIn("loudness", meta["note"].lower())

if __name__ == "__main__":
    unittest.main()
