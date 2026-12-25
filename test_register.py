import pathlib
import tempfile
import unittest
from unittest.mock import patch
from subprocess import CalledProcessError
import register


class RegisterTest(unittest.TestCase):
    def test_registration(self):
        with tempfile.TemporaryDirectory() as directory:
            path = pathlib.Path(directory, "wg0.conf")
            original = "[Interface]\nAddress = 10.1.1.1/24\n"
            path.write_text(original)
            path.chmod(0o600)
            with patch.object(register.pathlib, "Path", return_value=path), \
                 patch.object(register.os, "fstat") as stat, \
                 patch.object(register.subprocess, "check_output") as show, \
                 patch.object(register.subprocess, "run") as run:
                stat.return_value.st_uid = 0
                stat.return_value.st_mode = 0o600
                show.side_effect = lambda cmd, **kw: ("inet 10.1.1.1/24" if cmd[0]=="ip" else
                    "server" if cmd[-1]=="public-key" else "other 10.1.1.2/32")
                def add(ip):
                    return register.register("wg","wg0","server","newkey",ip+"/32")
                for ip in ["10.1.1.1","10.1.1.2","10.1.2.3"]:
                    self.assertNotEqual(add(ip),"OK")
                run.assert_not_called()
                run.side_effect = CalledProcessError(1,"wg")
                with self.assertRaises(CalledProcessError):
                    add("10.1.1.3")
                self.assertEqual(path.read_text(), original)
                run.side_effect = None
                self.assertEqual(add("10.1.1.3"),"OK")
                self.assertIn("AllowedIPs = 10.1.1.3/32",path.read_text())
                self.assertNotEqual(add("10.1.1.3"),"OK")
