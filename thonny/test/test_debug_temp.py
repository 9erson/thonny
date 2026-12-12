import os
import tempfile
import time
import unittest
from unittest import mock

from thonny import debug_temp


class DebugTempFilesTest(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.user_dir = mock.patch.object(
            debug_temp, "get_thonny_user_dir", return_value=self.temp.name
        )
        self.user_dir.start()
        self.addCleanup(self.user_dir.stop)

    def test_stable_paths_and_cleanup_preserve_editor_mapping(self):
        manager = debug_temp.DebugTempFiles()
        editor = mock.Mock()
        editor.get_code_view.return_value.get_content_as_bytes.return_value = b"print(1)\n"
        path = manager.write(editor)
        with open(path, "rb") as fp:
            self.assertEqual(fp.read(), b"print(1)\n")
        manager.finish()
        self.assertFalse(os.path.exists(path))
        self.assertIs(manager.editor_for_path(path), editor)
        self.assertEqual(manager.write(editor), path)
        manager.close_editor(editor)
        self.assertTrue(os.path.exists(path))  # Running debugger still needs the source.
        manager.finish()
        self.assertFalse(os.path.exists(path))
        self.assertIsNone(manager.editor_for_path(path))
        manager.close()

    def test_sweep_keeps_live_and_recent_processes(self):
        root = os.path.join(self.temp.name, "debug-temp")
        os.makedirs(root)
        for name in ("100-live", "200-dead", "300-recent"):
            os.mkdir(os.path.join(root, name))
        old = time.time() - debug_temp._MAX_AGE - 10
        for name in ("100-live", "200-dead"):
            os.utime(os.path.join(root, name), (old, old))
        with mock.patch.object(debug_temp, "_process_exists", side_effect=lambda pid: pid == 100):
            debug_temp.DebugTempFiles()
        self.assertEqual(set(os.listdir(root)), {"100-live", "300-recent"})


class DebugUntitledIntegrationTest(unittest.TestCase):
    def test_debug_uses_temp_path_and_shell_cwd(self):
        from thonny import running
        from thonny.plugins.cpython_frontend.cp_front import LocalCPythonProxy

        runner = running.Runner.__new__(running.Runner)
        runner._proxy = mock.Mock(spec=LocalCPythonProxy)
        runner._proxy.get_cwd.return_value = "/shell/cwd"
        runner.is_waiting_toplevel_command = mock.Mock(return_value=True)
        runner._get_active_arguments = mock.Mock(return_value=["argument"])
        runner.execute_script = mock.Mock()
        editor = mock.Mock()
        editor.is_untitled.return_value = True
        workbench = mock.Mock()
        workbench.get_editor_notebook.return_value.get_current_editor.return_value = editor
        workbench.get_option.return_value = True
        with (
            mock.patch.object(running, "get_workbench", return_value=workbench),
            mock.patch.object(
                debug_temp.manager, "write", return_value="/temp/untitled.py"
            ) as write,
        ):
            runner.execute_current("Debug")
        write.assert_called_once_with(editor)
        runner.execute_script.assert_called_once_with(
            "/temp/untitled.py", ["argument"], "/shell/cwd", "Debug"
        )
        editor.save_file.assert_not_called()

    def test_breakpoints_for_untitled_editor_use_temp_path(self):
        from thonny import editors

        editor = mock.Mock()
        editor.is_local.return_value = False
        editor.is_untitled.return_value = True
        editor.get_code_view.return_value.get_breakpoint_line_numbers.return_value = {3}
        workbench = mock.Mock()
        workbench.get_editor_notebook.return_value.get_all_editors.return_value = [editor]
        with (
            mock.patch.object(editors, "get_workbench", return_value=workbench),
            mock.patch.object(
                debug_temp.manager, "path_for_editor", return_value="/temp/untitled.py"
            ),
        ):
            self.assertEqual(editors.get_current_breakpoints(), {"/temp/untitled.py": {3}})


if __name__ == "__main__":
    unittest.main()
