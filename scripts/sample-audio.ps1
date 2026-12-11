param([string]$OutputPath = '.runtime\qa\release-plan.wav')
$ErrorActionPreference = 'Stop'
Add-Type -AssemblyName System.Speech
$file = [IO.Path]::GetFullPath($OutputPath)
[IO.Directory]::CreateDirectory([IO.Path]::GetDirectoryName($file)) | Out-Null
$voice = New-Object System.Speech.Synthesis.SpeechSynthesizer
try {
    $voice.Rate = -1
    $voice.SetOutputToWaveFile($file)
    $voice.Speak('The team decided to launch the website on Friday. Alice will prepare the release notes by Thursday. The design review is complete.')
} finally { $voice.Dispose() }
Write-Output $file
