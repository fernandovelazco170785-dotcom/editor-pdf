"""Los archivos para abrir Pliego con doble clic en Windows."""

from pathlib import Path
import unittest

ROOT = Path(__file__).resolve().parent.parent


class TestLauncher(unittest.TestCase):
    def test_cmd_files_are_plain_windows_batch_files(self):
        for name in ("Abrir Pliego.cmd", "Crear acceso directo.cmd"):
            with self.subTest(name=name):
                data = (ROOT / name).read_bytes()
                # cmd.exe lee el archivo con la página de códigos de la consola: sin tildes ni BOM.
                self.assertTrue(data.isascii())
                self.assertTrue(data.startswith(b"@echo off\r\n"))
                self.assertNotIn(b"\n", data.replace(b"\r\n", b""))

    def test_launcher_starts_pliego_without_a_console(self):
        text = (ROOT / "Abrir Pliego.cmd").read_text()
        self.assertIn('cd /d "%~dp0"', text)
        # El mismo puerto que en PowerShell: el navegador guarda firmas y permisos por dirección.
        self.assertIn('start "" ".venv\\Scripts\\pythonw.exe" app.py --port 5193', text)
        # Sin --server, app.py abre el navegador y se cierra solo al cerrar la pestaña.
        self.assertNotIn("--server", text)
        self.assertTrue((ROOT / "app.py").exists())

    def test_shortcut_points_to_the_launcher_and_icon(self):
        text = (ROOT / "Crear acceso directo.cmd").read_text()
        self.assertIn("'Abrir Pliego.cmd'", text)
        self.assertIn("'assets\\pliego.ico'", text)
        self.assertIn("GetFolderPath('Desktop')", text)
        self.assertEqual((ROOT / "assets" / "pliego.ico").read_bytes()[:4], b"\x00\x00\x01\x00")


if __name__ == "__main__":
    unittest.main()
