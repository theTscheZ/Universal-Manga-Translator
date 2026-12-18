"""CUDA selection, bounded fallback and desktop defaults."""

import os
import tempfile
from pathlib import Path
from unittest import TestCase
from unittest.mock import Mock, patch

import numpy as np
from PIL import Image

from manga_translator import baberu, ocr_runtime, page
from manga_translator.desktop_service import DesktopService
from manga_translator.jobs import job_settings


class RuntimeTests(TestCase):
    def test_baberu_tracks_device_per_page_including_mid_page_fallback(self):
        vision, prime, step = Mock(), Mock(), Mock()
        vision.run.return_value = [np.zeros((1, 2))]
        prime.run.return_value = [np.array([[[0, 0, 1, 0]]])]
        image = Image.new("RGB", (20, 20))

        def recognize(*args):
            for device in ("cuda", "cpu"):
                vision.backend = device
                baberu.read(image, Path("."))
            return {"seconds": {"ocr": 1.}}

        with (patch.object(baberu, "_load", return_value=((vision, prime, step), [])) as load,
              patch.object(page, "_recognize", side_effect=recognize)):
            result = page.recognize(image, "en", True, "", Path("."), False, use_gpu=True)
            load.assert_called_with(Path("."), use_gpu=True)
            self.assertEqual(result["baberu_reads"], 2)
            self.assertEqual(result["baberu_backend"], "mixed")
            self.assertEqual(result["seconds"], {"ocr": 1.})
            self.assertIn("CUDA → CPU", ocr_runtime.backend_label(result))
            page.recognize(image, "en", True, "", Path("."), False, use_gpu=False)
            load.assert_called_with(Path("."), use_gpu=False)
            self.assertIsNone(baberu._active_page.get())

    def test_gpu_label_only_names_observed_devices(self):
        self.assertEqual(ocr_runtime.backend_label({}), "")
        self.assertEqual(ocr_runtime.backend_label({"koharu_backend": "cuda", "baberu_backend": "cpu"}),
                         "Koharu CUDA · Baberu-Bild CPU")

    def make_runtime(self, available=True):
        ort = Mock()
        ort.get_available_providers.return_value = [ocr_runtime.CUDA, ocr_runtime.CPU] if available else [ocr_runtime.CPU]
        return ort

    def test_explicit_cpu_does_not_initialize_cuda(self):
        ort = self.make_runtime()
        with (patch.object(ocr_runtime, "runtime", return_value=ort),
              patch.object(ocr_runtime, "_prepare_cuda") as prepare):
            model = ocr_runtime.session("weights", 4, False)
        prepare.assert_not_called()
        self.assertEqual(model.backend, "cpu")
        self.assertEqual(ort.InferenceSession.call_args.kwargs["providers"], [ocr_runtime.CPU])

    def test_cuda_error_at_run_recovers_once_and_sticks_to_cpu(self):
        ort = self.make_runtime()
        gpu = Mock()
        gpu.get_providers.return_value = [ocr_runtime.CUDA, ocr_runtime.CPU]
        gpu.run.side_effect = RuntimeError("CUDA ran out of memory")
        cpu = Mock()
        cpu.run.return_value = ["same inference on CPU"]
        ort.InferenceSession.side_effect = [gpu, cpu]
        with (patch.object(ocr_runtime, "runtime", return_value=ort),
              patch.object(ocr_runtime, "_prepare_cuda", return_value=True)):
            model = ocr_runtime.session("weights", 4, True)
            self.assertEqual(model.backend, "cuda")
            self.assertEqual(model.run(["boxes"], {"input": 1}), cpu.run.return_value)
            self.assertEqual(model.backend, "cpu")
            model.run(["boxes"], {"input": 2})
        gpu.run.assert_called_once()
        self.assertEqual(cpu.run.call_count, 2)
        self.assertEqual(ort.InferenceSession.call_args_list[0].kwargs["providers"], [ocr_runtime.CUDA, ocr_runtime.CPU])
        self.assertEqual(ort.InferenceSession.call_args_list[1].kwargs["providers"], [ocr_runtime.CPU])

    def test_cuda_can_release_unused_workspace_between_successful_pages(self):
        ort = self.make_runtime()
        gpu = Mock()
        gpu.get_providers.return_value = [ocr_runtime.CUDA, ocr_runtime.CPU]
        ort.InferenceSession.return_value = gpu
        with (patch.object(ocr_runtime, "runtime", return_value=ort),
              patch.object(ocr_runtime, "_prepare_cuda", return_value=True)):
            model = ocr_runtime.session("weights", 4, True, release_gpu_memory=True)
            model.run(["boxes"], {"input": 1})
            model.run(["boxes"], {"input": 2})
            self.assertEqual(model.backend, "cuda")
        self.assertEqual(ort.InferenceSession.call_count, 1)
        self.assertEqual(ort.RunOptions.call_count, 2)
        self.assertEqual(ort.RunOptions.return_value.add_run_config_entry.call_count, 2)
        ort.RunOptions.return_value.add_run_config_entry.assert_called_with(
            "memory.enable_memory_arena_shrinkage", "gpu:0")
        self.assertEqual(gpu.run.call_args.args[2], ort.RunOptions.return_value)

    def test_cuda_setup_failure_or_silent_fallback_is_not_reported_as_gpu(self):
        for initial in (OSError("missing CUDA DLL"), Mock()):
            initial_is_error = isinstance(initial, Exception)
            if not initial_is_error:
                initial.get_providers.return_value = [ocr_runtime.CPU]
            ort = self.make_runtime()
            ort.InferenceSession.side_effect = [initial, Mock()]
            with (patch.object(ocr_runtime, "runtime", return_value=ort),
                  patch.object(ocr_runtime, "_prepare_cuda", return_value=True)):
                model = ocr_runtime.session("weights", 4, True)
            self.assertEqual(model.backend, "cpu")
            self.assertEqual(ort.InferenceSession.call_args.kwargs["providers"], [ocr_runtime.CPU])

    def test_registers_lazy_cudnn_plugin_paths_for_this_process_once(self):
        with tempfile.TemporaryDirectory() as temporary:
            directory = Path(temporary)
            paths = [directory / "nvidia" / name / "bin" for name in ("cublas", "cudnn")]
            for path in paths:
                path.mkdir(parents=True)
            handles = []
            with (patch.object(ocr_runtime, "bundle", return_value=directory),
                  patch.object(ocr_runtime, "_CUDA_DLL_HANDLES", handles),
                  patch.object(ocr_runtime.os, "add_dll_directory", side_effect=[Mock(), Mock()], create=True) as add,
                  patch.dict(os.environ, {"PATH": "original-search"})):
                ocr_runtime._register_bundle_dlls()
                ocr_runtime._register_bundle_dlls()
                self.assertEqual(os.environ["PATH"].split(os.pathsep),
                                 [*(str(path.resolve()) for path in paths), "original-search"])
                self.assertEqual(len(handles), 2)
                self.assertEqual(add.call_count, 2)

    def test_runtime_install_is_isolated_and_not_repeated(self):
        with tempfile.TemporaryDirectory() as temporary:
            target = Path(temporary) / "gpu-bundle"
            commands = []

            def success(command, **_):
                commands.append(command)
                if "--target" in command:
                    directory = Path(command[command.index("--target") + 1])
                    directory.mkdir()
                    (directory / "runtime.dll").touch()
                return Mock(returncode=0)

            with (patch.object(ocr_runtime, "supported", return_value=True),
                  patch.object(ocr_runtime, "bundle", return_value=target),
                  patch.object(ocr_runtime.subprocess, "CREATE_NO_WINDOW", 0, create=True),
                  patch.object(ocr_runtime.subprocess, "run", side_effect=success)):
                ocr_runtime.install(Mock())
                self.assertTrue((target / ".ready").is_file())
                ocr_runtime.install(Mock())
            self.assertEqual(len(commands), 2)
            self.assertNotEqual(commands[0][commands[0].index("--target") + 1], str(target))
            self.assertIn("onnxruntime-gpu==1.24.4", commands[0])

    def test_gpu_on_by_default_and_explicit_off_is_persisted(self):
        with tempfile.TemporaryDirectory() as temporary:
            service = DesktopService(Path(temporary) / "queue.sqlite3")
            self.assertIs(service.settings()["ocr_use_gpu"], True)
            self.assertIs(job_settings()["ocr_use_gpu"], True)
            service.save({**service.settings(), "ocr_use_gpu": False})
            self.assertIs(service._options(service.settings(), False)["ocr_use_gpu"], False)
