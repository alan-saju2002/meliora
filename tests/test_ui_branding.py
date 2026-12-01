import unittest
from pathlib import Path

class TestUIBranding(unittest.TestCase):
    def setUp(self):
        self.base_dir = Path(__file__).resolve().parent.parent
        self.templates_dir = self.base_dir / "templates"

    def test_student_register_splash(self):
        reg_file = self.templates_dir / "student_register.html"
        self.assertTrue(reg_file.exists())
        content = reg_file.read_text(encoding="utf-8")
        
        self.assertIn("classic-intro-splash", content)
        self.assertTrue("csm_logo.png" in content or "csm_logo_clean.png" in content)
        self.assertIn("CSM INTER-EPARCHIAL", content)
        self.assertIn("kalolsavam_acrylic_paint.png", content)
        self.assertIn("MELIORA 2K27", content)
        self.assertIn("user_margamkali.jpg", content)
        self.assertIn("user_mime.jpg", content)
        self.assertTrue("symbol-music-notes" in content or "bg-music-notes" in content)
        self.assertNotIn("symbol-music-clef", content)
        self.assertTrue("symbol-paint-palette" in content or "bg-paint-palette" in content)
        self.assertNotIn("click anywhere to continue", content.lower())
        self.assertIn("setTimeout(dismissIntro, 2000)", content)

    def test_index_no_kalolsavam_jpg(self):
        index_file = self.templates_dir / "index.html"
        self.assertTrue(index_file.exists())
        content = index_file.read_text(encoding="utf-8")
        
        self.assertNotIn("kalolsavam.jpg", content)
        self.assertIn("കലോത്സവം", content)
        self.assertIn("MELIORA 2K27", content)
        self.assertNotIn("hero-kalolsavam-insignia", content)

    def test_point_table_grade_columns(self):
        index_file = self.templates_dir / "index.html"
        content = index_file.read_text(encoding="utf-8")
        self.assertIn("Single Items", content)
        self.assertIn("Group Items", content)
        self.assertIn("1st Prize", content)
        self.assertIn("2nd Prize", content)
        self.assertIn("3rd Prize", content)
        self.assertIn("Grade A", content)
        self.assertIn("Grade B", content)
        self.assertIn("Grade C", content)
        self.assertIn("Total", content)

if __name__ == "__main__":
    unittest.main()

