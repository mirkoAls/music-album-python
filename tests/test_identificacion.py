"""Pruebas locales de identificacion, sin consultar servicios externos."""

import json
import sys
import unittest
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import Mock, patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from tagger.acoustid import AcoustIDClient
from tagger.itunes import ItunesClient
from tagger.musicbrainz import MusicBrainzClient
from tagger.pipeline import analyze
from tagger.providers import Providers


ID = "11111111-1111-1111-1111-111111111111"
OTHER_ID = "22222222-2222-2222-2222-222222222222"
ARTIST = "Grupo de Prueba"
TITLE = "Tema de Prueba"
CREDIT = [{"artist": {"name": ARTIST}}]


class IdentificacionTest(unittest.TestCase):
    def setUp(self):
        temp = TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name)

    def test_itunes_separa_grabaciones_por_duracion_y_version(self):
        client = ItunesClient(self.root / "itunes.json")
        self.addCleanup(client.close)
        client._get = Mock(return_value={"results": [
            {"trackName": TITLE + " (En Vivo)", "artistName": ARTIST,
             "trackTimeMillis": 200000, "collectionName": "Directo"},
            {"trackName": TITLE, "artistName": ARTIST,
             "trackTimeMillis": 245000, "collectionName": "Estudio largo"},
            {"trackName": TITLE, "artistName": ARTIST,
             "trackTimeMillis": 201000, "collectionName": "Estudio"},
        ]})
        self.assertEqual(client.lookup(ARTIST, TITLE, duration=200)["album"], "Estudio")
        self.assertEqual(client.lookup(ARTIST, TITLE, duration=245)["album"], "Estudio largo")
        self.assertEqual(client.lookup(ARTIST, TITLE + " (Live)", duration=200)["album"],
                         "Directo")

    def test_musicbrainz_usa_la_duracion_antes_de_elegir_edicion(self):
        client = MusicBrainzClient(self.root / "musicbrainz.json")
        self.addCleanup(client.close)
        common = {"title": TITLE, "artist-credit": CREDIT, "ext:score": "100"}
        client._search = Mock(return_value={"recording-list": [
            dict(common, id=OTHER_ID, length="245000", **{
                "release-list": [{"title": "Largo", "date": "2000"}]}),
            dict(common, id=ID, length="201000", **{
                "release-list": [{"title": "Corto", "date": "2020"}]}),
        ]})
        self.assertEqual(client.lookup(ARTIST, TITLE, duration=200)["recording_id"], ID)
        self.assertEqual(client.lookup(ARTIST, TITLE, duration=245)["recording_id"], OTHER_ID)

    def test_itunes_hace_un_solo_intento_final(self):
        providers = Providers(self.root, use_deezer=False,
                              use_musicbrainz=False, use_lastfm=False)
        self.addCleanup(providers.close)
        providers.itunes.lookup = Mock(return_value={
            "artist": ARTIST, "title": TITLE, "album": "Disco", "duration": 200,
        })
        result = providers.consensus_lookup(ARTIST, TITLE, duration=200)
        self.assertEqual(result["confidence"], "media")
        providers.itunes.lookup.assert_called_once()

    def test_coincidir_en_album_no_confirma_un_titulo_parecido(self):
        providers = Providers(self.root, use_deezer=False, use_itunes=False,
                              use_musicbrainz=False, use_lastfm=False)
        self.addCleanup(providers.close)
        common = {"artist": ARTIST, "title": TITLE + " Dos", "album": "Disco",
                  "duration": 200}
        result = providers._consensus(
            [dict(common, source="deezer"), dict(common, source="itunes")],
            artist=ARTIST, title=TITLE, duration=200)
        self.assertEqual(result["confidence"], "revisar")

    def test_huella_recupera_una_pista_sin_nombre_y_rechaza_ambiguedad(self):
        path = self.root / "Interprete desconocido" / "01 Pista 1.mp3"
        path.parent.mkdir()
        path.touch()
        providers = Providers(self.root, use_deezer=False, use_itunes=False,
                              use_musicbrainz=False, use_lastfm=False)
        self.addCleanup(providers.close)
        providers.musicbrainz = MusicBrainzClient(self.root / "musicbrainz.json")
        providers.acoustid = AcoustIDClient("app-ficticia", "fpcalc", "usuario-ficticio")
        response = Mock()
        providers.acoustid._session.post = Mock(return_value=response)
        raw = dict.fromkeys(("artist", "title", "album", "albumartist",
                             "date", "genre", "tracknumber"), "")
        recording = {
            "id": ID, "title": TITLE, "artist-credit": CREDIT, "length": "200000",
            "release-list": [{"id": OTHER_ID, "title": "Disco", "date": "2010"}],
        }
        fpcalc = Mock(stdout=json.dumps({"duration": 200, "fingerprint": "AQTEST"}))
        with patch("tagger.acoustid.subprocess.run", return_value=fpcalc), \
                patch("tagger.tags.read_tags", return_value=raw), \
                patch("tagger.tags.read_basic_audio_info", return_value={"duration": 200}), \
                patch("tagger.musicbrainz.musicbrainzngs.get_recording_by_id",
                      return_value={"recording": recording}) as metadata:
            candidate = {"id": ID, "duration": 200}
            response.json.return_value = {"status": "ok", "results": [
                {"score": 0.99, "recordings": [candidate, {"id": OTHER_ID, "duration": 200}]},
            ]}
            self.assertIsNone(providers.fingerprint_lookup(path, duration=200))
            metadata.assert_not_called()
            providers.acoustid._matches.clear()

            response.json.return_value = {"status": "ok", "results": [
                {"score": 0.99, "recordings": [candidate, {"id": OTHER_ID, "duration": 246}]},
            ]}
            proposals, note = analyze(path, self.root, mb_client=providers)
            found = {p.field: p.new for p in proposals if p.source == "acoustid"}
            self.assertEqual(found["artist"], ARTIST)
            self.assertEqual(found["title"], TITLE)
            self.assertEqual(found["album"], "Disco")
            self.assertIn("huella", note)
            self.assertEqual(metadata.call_args.args, (ID,))
            sent = providers.acoustid._session.post.call_args.kwargs
            self.assertEqual(sent["headers"]["Acoustid-User-Key"], "usuario-ficticio")
            self.assertEqual(sent["data"]["fingerprint"], "AQTEST")
            self.assertEqual(set(sent["data"]), {"format", "meta", "duration", "fingerprint"})


if __name__ == "__main__":
    unittest.main()
