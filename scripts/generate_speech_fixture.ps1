param(
    [string]$OutputDirectory = (Join-Path $PSScriptRoot '../sample-data/evaluation')
)

# Offline evaluation fixture. The text is original and CC0. Synthesized voice
# output is for local evaluation and remains subject to the installed engine's
# license; the generated WAV is not a repository distribution asset.
$ErrorActionPreference = 'Stop'
$taskOutput = [System.IO.Path]::GetFullPath($OutputDirectory)
New-Item -ItemType Directory -Path $taskOutput -Force | Out-Null
$taskWave = Join-Path $taskOutput 'speech.wav'
$taskText = @'
This is a spoken lecture about recording scientific measurements. Today we compare the temperature of water in three different containers. Write down the time, read the thermometer carefully, and describe what you observe. Our experiment uses a glass bottle, a metal cup, and a wooden bowl. Keep the measurements in a notebook so another person can repeat the same procedure tomorrow. This recording contains spoken instructions and no musical performance.
'@
$taskEngine = ''

try {
    Add-Type -AssemblyName System.Speech
    $taskSynth = New-Object System.Speech.Synthesis.SpeechSynthesizer
    $taskVoices = @($taskSynth.GetInstalledVoices() | Where-Object { $_.Enabled })
    if ($taskVoices.Count -eq 0) { throw 'No installed System.Speech voice is available.' }
    $taskSynth.SelectVoice($taskVoices[0].VoiceInfo.Name)
    $taskEngine = $taskVoices[0].VoiceInfo.Name
    $taskSynth.Rate = 0
    $taskSynth.SetOutputToWaveFile($taskWave)
    $taskSynth.Speak($taskText)
    $taskSynth.Dispose()
} catch {
    if ($null -ne $taskSynth) { $taskSynth.Dispose() }
    try {
        $taskVoice = New-Object -ComObject SAPI.SpVoice
        $taskStream = New-Object -ComObject SAPI.SpFileStream
        $taskStream.Open($taskWave, 3, $false)
        $taskVoice.AudioOutputStream = $taskStream
        $taskEngine = $taskVoice.Voice.GetDescription()
        [void]$taskVoice.Speak($taskText)
        $taskStream.Close()
    } catch {
        throw 'Windows speech synthesis is unavailable. Install an offline Windows voice or supply a permitted speech recording; do not substitute noise for a speech evaluation.'
    }
}

if (-not (Test-Path -LiteralPath $taskWave) -or (Get-Item -LiteralPath $taskWave).Length -lt 1000) {
    throw 'Speech synthesis did not create a valid recording.'
}
[System.IO.File]::WriteAllText((Join-Path $taskOutput 'speech.txt'), $taskText, [System.Text.UTF8Encoding]::new($false))
$taskMetadata = @{
    source = 'Original text synthesized offline with an installed Windows voice'
    voice = $taskEngine
    expected_class = 'speech'
    text_license = 'CC0-1.0'
    audio_license = 'Local evaluation only; governed by the installed voice provider license'
    contains_singing = $false
    contains_music = $false
}
[System.IO.File]::WriteAllText((Join-Path $taskOutput 'speech.metadata.json'), ($taskMetadata | ConvertTo-Json), [System.Text.UTF8Encoding]::new($false))
Write-Output "Generated offline speech fixture: $taskWave"
