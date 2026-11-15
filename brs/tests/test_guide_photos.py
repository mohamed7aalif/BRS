"""Protect reference photo attribution and prevent stale identity/photo pairings."""
import json
import sys
import tempfile
import unittest
from pathlib import Path

HERE=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(HERE))
from app import create_app
from storage import update_record

class GuidePhotoTests(unittest.TestCase):
    def test_attributed_assets_and_identity_change(self):
        manifest=json.loads((HERE/'guide_photos.json').read_text(encoding='utf-8'))
        self.assertTrue(manifest)
        for photo in manifest.values():
            self.assertTrue(photo['url'].startswith('/static/guide-photos/'))
            self.assertTrue((HERE/photo['url'].lstrip('/')).is_file())
            self.assertTrue(photo['credit'])
            self.assertTrue(photo['source_url'].startswith('https://'))
            self.assertTrue(photo['license_url'].startswith('https://'))
            self.assertTrue(photo['rights_status'])
            self.assertGreater(photo['width'],0)
        engine=type('MetadataOnlyRecognizer',(),{'catalogue_profile':'combined634'})()
        with tempfile.TemporaryDirectory(prefix='guide_check_',dir=HERE) as temporary:
            app=create_app(temporary,engine,testing=True)
            client=app.test_client()
            rows=client.get('/api/species').get_json()['records']
            illustrated=next(r for r in rows if 'photo' in r)
            self.assertEqual(illustrated['photo']['scientific_name'],illustrated['scientific_name'])
            index=illustrated['id']
            self.assertIn('photo',client.get(f'/api/species/{index}').get_json())
            update_record(app.extensions['bird_database'],index,{'scientific_name':'Creator corrected identity'})
            self.assertNotIn('photo',client.get(f'/api/species/{index}').get_json())

if __name__=='__main__':unittest.main()
