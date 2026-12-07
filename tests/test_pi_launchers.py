# Code written with assistance from OpenAI ChatGPT (Codex).
import configparser
import importlib.util
import json
import os
from pathlib import Path
import re
import shlex
import subprocess
import sys
import tempfile
import unittest
from unittest.mock import Mock, patch

ROOT = Path(__file__).resolve().parents[1]
spec = importlib.util.spec_from_file_location('pi_launcher', ROOT/'tools/pi_launcher.py')
launcher = importlib.util.module_from_spec(spec)
spec.loader.exec_module(launcher)


def desktop_command(path):
    config = configparser.ConfigParser(interpolation=None)
    config.read(path)
    raw = config['Desktop Entry']['Exec']
    escapes = {'s':' ', 'n':'\n', 't':'\t', 'r':'\r', '\\':'\\'}
    expanded = re.sub(r'\\([sntr\\])', lambda match:escapes[match[1]], raw)
    return config, shlex.split(expanded)


def fake_project(folder):
    folder.mkdir(parents=True)
    (folder/'JScratch').mkdir()
    (folder/'JScratch/canvas.html').write_text('test')
    (folder/'main.py').write_text('')
    (folder/'website.py').write_text('')
    (folder/'tests').mkdir()
    (folder/'tests/demo.py').write_text('')
    (folder/'tests/website_test.py').write_text('')
    (folder/'tools').mkdir()
    (folder/'tools/component_test.py').write_text('')
    (folder/'tools/app_menu.py').write_text('')
    (folder/'tools/log_viewer.py').write_text('')
    (folder/'tools/pi_launcher.py').write_text('import sys,json;print(json.dumps(sys.argv))')


class LauncherTests(unittest.TestCase):
    def test_shortcuts_find_project_and_choose_correct_script(self):
        for desktop, target in [('Run Tea Maker.desktop','main.py'),('Run Website Only.desktop','website.py'),('Run Demo.desktop','tests/demo.py'),('Website Test.desktop','tests/website_test.py'),('comp test.desktop','tools/component_test.py'),('Comp Tools.desktop','tools/component_test.py'),('00 All Apps.desktop','tools/app_menu.py'),('Open Error Logs.desktop','tools/log_viewer.py')]:
            config, command = desktop_command(ROOT/'shortcuts'/desktop)
            self.assertEqual(config['Desktop Entry']['Terminal'],'false')
            self.assertEqual(command[-1],target)
            compile(command[2],'<desktop launcher>','exec')
            for location in ['PHYS-351-Final-Project','Documents/PHYS-351-Final-Project/final','Documents/odd project/final']:
                with tempfile.TemporaryDirectory() as tmp:
                    project = Path(tmp)/location
                    fake_project(project)
                    result = subprocess.run([sys.executable]+command[1:],env={**os.environ,'HOME':tmp},capture_output=True,text=True,timeout=10)
                    self.assertEqual(result.returncode,0,result.stderr)
                    self.assertEqual(json.loads(result.stdout),[str(project/'tools/pi_launcher.py'),target])

    def test_broken_virtual_environment_is_skipped(self):
        with tempfile.TemporaryDirectory() as tmp:
            project=Path(tmp)
            candidate=project/'.venv/bin/python3'
            candidate.parent.mkdir(parents=True)
            candidate.write_text('#!/bin/sh\nexit 1\n')
            candidate.chmod(0o755)
            self.assertEqual(launcher.choose_python(project),sys.executable)

    def test_complete_hardware_environment_beats_gpio_only_python(self):
        with tempfile.TemporaryDirectory() as tmp:
            project=Path(tmp)
            candidate=project/'.venv/bin/python3'
            candidate.parent.mkdir(parents=True)
            candidate.touch();candidate.chmod(0o755)
            def probe(command, **kwargs):
                if command[-1]=='import sys':
                    return Mock(returncode=0)
                complete='adafruit_aw9523' in command[-1]
                return Mock(returncode=1 if complete and command[0]==sys.executable else 0)
            with patch.object(launcher.sys,'platform','linux'),patch.object(launcher.subprocess,'run',side_effect=probe):
                self.assertEqual(launcher.choose_python(project),str(candidate))

    def test_working_expander_venv_beats_gpio_only_system_when_full_dependencies_are_missing(self):
        with tempfile.TemporaryDirectory() as tmp:
            project=Path(tmp)
            candidate=project/'.venv/bin/python3'
            candidate.parent.mkdir(parents=True)
            candidate.touch();candidate.chmod(0o755)
            def probe(command, **kwargs):
                code=command[-1]
                if code=='import sys':
                    return Mock(returncode=0)
                if 'smbus2' in code:
                    return Mock(returncode=1)
                available = (command[0]==str(candidate)) == ('adafruit_aw9523' in code)
                return Mock(returncode=0 if available else 1)
            with patch.object(launcher.sys,'platform','linux'),patch.object(launcher.subprocess,'run',side_effect=probe):
                self.assertEqual(launcher.choose_python(project),str(candidate))

    def test_non_hardware_apps_do_not_require_gpio_or_blinka(self):
        with tempfile.TemporaryDirectory() as tmp, patch.object(launcher.sys,'platform','linux'), patch.object(launcher.subprocess,'run') as probe:
            self.assertEqual(launcher.choose_python(Path(tmp),hardware=False),sys.executable)
            probe.assert_not_called()

    def test_helper_launches_demo_with_its_own_log(self):
        with tempfile.TemporaryDirectory() as tmp:
            home = Path(tmp)
            project = home/'project'
            fake_project(project)
            process = Mock()
            process.wait.return_value = 0
            with patch.object(launcher, '__file__', str(project/'tools/pi_launcher.py')), \
                 patch.object(launcher.Path, 'home', return_value=home), \
                 patch.object(launcher.sys, 'argv', ['pi_launcher.py', 'demo.py']), \
                 patch.object(launcher.subprocess, 'Popen', return_value=process) as popen:
                self.assertEqual(launcher.main(), 0)
            self.assertEqual(popen.call_args.args[0][-1], str(project.resolve()/'tests/demo.py'))
            self.assertTrue((home/'.cache/bob-omb-tea/demo.log').is_file())

    def test_helper_launches_with_project_directory_and_log_without_terminal(self):
        with tempfile.TemporaryDirectory() as tmp:
            home=Path(tmp)
            project=home/'project'
            fake_project(project)
            process=Mock()
            process.wait.return_value=0
            with patch.object(launcher,'__file__',str(project/'tools/pi_launcher.py')), \
                 patch.object(launcher.Path,'home',return_value=home), \
                 patch.object(launcher.sys,'argv',['pi_launcher.py','main.py']), \
                 patch.object(launcher.subprocess,'Popen',return_value=process) as popen:
                self.assertEqual(launcher.main(),0)
            self.assertEqual(popen.call_args.args[0][-1],str(project.resolve()/'main.py'))
            self.assertEqual(popen.call_args.kwargs['cwd'],str(project.resolve()))
            self.assertTrue(popen.call_args.kwargs['start_new_session'])
            self.assertTrue((home/'.cache/bob-omb-tea/main.log').is_file())


if __name__ == '__main__':unittest.main()
