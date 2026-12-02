"""All-apps menu dispatch, shutdown-before-launch, and graphical diagnostics."""
from pathlib import Path
import sys
import tempfile
import unittest
from unittest.mock import Mock,patch

ROOT=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT))
from tools import app_menu


class AppMenuTests(unittest.TestCase):
    def test_all_apps_use_shared_launcher(self):
        for choice,target in app_menu.APPS.items():
            with self.subTest(choice=choice),patch.object(app_menu.subprocess,'Popen') as popen:
                app_menu.launch(choice)
                self.assertEqual(popen.call_args.args[0],
                    [sys.executable,str(ROOT/'tools/pi_launcher.py'),target])
                self.assertTrue(popen.call_args.kwargs['start_new_session'])

    def test_menu_closes_before_launching_selection(self):
        events=[]
        def website(**settings):
            self.assertTrue(settings['app_mode'])
            self.assertEqual(settings['app_id'],'tea-app-menu')
            app_menu.MenuHandler.selected='components'
            events.append('browser closed')
        with patch.object(app_menu.website,'website_start',side_effect=website), \
             patch.object(app_menu.website,'PORT',8000), \
             patch.object(app_menu,'launch',side_effect=lambda choice:events.append(choice)):
            app_menu.main()
        self.assertEqual(events,['browser closed','components'])

    def test_close_without_selection_does_not_launch(self):
        with patch.object(app_menu.website,'website_start'),patch.object(app_menu.website,'PORT',8000),patch.object(app_menu,'launch') as launch:
            app_menu.main()
        launch.assert_not_called()

    def test_gpio_report_opens_file_without_terminal(self):
        with tempfile.TemporaryDirectory() as tmp,patch.object(app_menu.Path,'home',return_value=Path(tmp)), \
             patch.object(app_menu.subprocess,'run') as run,patch.object(app_menu.subprocess,'Popen') as popen:
            app_menu.launch('report')
            self.assertEqual(run.call_args.args[0], [sys.executable,str(ROOT/'tools/gpio_report.py')])
            self.assertEqual(popen.call_args.args[0][-1],str(Path(tmp)/'.cache/bob-omb-tea/gpio_report.log'))
