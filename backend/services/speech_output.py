"""Generate answer audio with the Windows offline speech synthesizer."""

import os
import subprocess
from pathlib import Path

_SCRIPT = """
$ErrorActionPreference = 'Stop'
Add-Type -AssemblyName System.Speech
$reader = [IO.StreamReader]::new([Console]::OpenStandardInput(), [Text.Encoding]::UTF8)
$text = $reader.ReadToEnd()
$voice = [System.Speech.Synthesis.SpeechSynthesizer]::new()
$wav = [IO.MemoryStream]::new()
try {
    $voice.SetOutputToWaveStream($wav)
    $voice.Speak($text)
    $voice.SetOutputToNull()
    $wav.Position = 0
    $wav.CopyTo([Console]::OpenStandardOutput())
} finally {
    $voice.Dispose()
    $wav.Dispose()
}
"""


def synthesize(text):
    if os.name != "nt":
        raise OSError("Windows speech is unavailable.")
    executable = (
        Path(os.environ["SystemRoot"])
        / "System32/WindowsPowerShell/v1.0/powershell.exe"
    )
    result = subprocess.run(
        [str(executable), "-NoProfile", "-NonInteractive", "-Command", _SCRIPT],
        input=text.encode("utf-8"),
        capture_output=True,
        timeout=60,
        creationflags=subprocess.CREATE_NO_WINDOW,
        check=False,
    )
    if result.returncode or not result.stdout.startswith(b"RIFF"):
        raise OSError("Install an offline speech voice on the Windows host.")
    return result.stdout
