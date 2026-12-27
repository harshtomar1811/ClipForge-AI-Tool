# Tests the speech models on this computer and writes reports\ai-check.md.
#   .\clipforge check-ai            everything, about 15 minutes
#   .\clipforge check-ai --quick    without the test with 60 minutes of sound
. (Join-Path $PSScriptRoot 'common.ps1')

Assert-Ready
$env:PYTHONUTF8 = '1'

# Windows can speak, and it reports when each word begins. That gives a recording
# whose words, times and speakers are known exactly.
Add-Type -AssemblyName 'System.Speech'
$speechFile = [System.Speech.Synthesis.SpeechSynthesizer].Assembly.Location
Add-Type -ReferencedAssemblies $speechFile -TypeDefinition @'
using System.Collections.Generic;
using System.Speech.AudioFormat;
using System.Speech.Synthesis;

public static class ClipForgeVoice
{
    public static string[] EnglishVoices()
    {
        var names = new List<string>();
        using (var speaker = new SpeechSynthesizer())
        {
            foreach (InstalledVoice voice in speaker.GetInstalledVoices())
            {
                if (voice.Enabled && voice.VoiceInfo.Culture.TwoLetterISOLanguageName == "en")
                {
                    names.Add(voice.VoiceInfo.Name);
                }
            }
        }
        return names.ToArray();
    }

    // Returns three numbers for each word: start in milliseconds, position, length.
    public static int[] Speak(string voice, string text, string path)
    {
        var numbers = new List<int>();
        using (var speaker = new SpeechSynthesizer())
        {
            speaker.SelectVoice(voice);
            speaker.SpeakProgress += delegate(object sender, SpeakProgressEventArgs word)
            {
                lock (numbers)
                {
                    numbers.Add((int)word.AudioPosition.TotalMilliseconds);
                    numbers.Add(word.CharacterPosition);
                    numbers.Add(word.CharacterCount);
                }
            };
            speaker.SetOutputToWaveFile(path, new SpeechAudioFormatInfo(16000, AudioBitsPerSample.Sixteen, AudioChannel.Mono));
            speaker.Speak(text);
            speaker.SetOutputToNull();
        }
        lock (numbers) { return numbers.ToArray(); }
    }
}
'@

$sentences = @(
    'Welcome back to the show, and thank you for joining us today.',
    'Thank you for the invitation. I listen to your show every single week.',
    'Today we want to talk about short videos and how people make them.',
    'That is a good topic, because most people still cut every clip by hand.',
    'How long does it take you to find the best part of a long interview?',
    'Usually about three hours. I have to watch the whole recording twice.',
    'So a computer that finds the interesting moments would save a lot of time.',
    'Yes, but it must understand the meaning. Loud moments are not always good moments.',
    'What makes a short clip work well for someone who does not know the show?',
    'It needs a clear beginning, one simple idea, and an ending that feels complete.',
    'And what is the most common mistake that new creators make?',
    'They start too early. The first two seconds decide whether anybody keeps watching.',
    'Let us look at an example from last month. The guest told a story about his first job.',
    'I remember that story. The clip worked because it answered a question that everyone has.'
)

$folder = Join-Path $DataDir 'checks\ai'
New-Item -ItemType Directory -Force -Path $folder | Out-Null
$voices = [string[]]@([ClipForgeVoice]::EnglishVoices() | Select-Object -First 2)
if ($voices.Count -eq 0) { throw 'Windows has no English voice. Add one in Settings, Time and language, Speech.' }

Write-Title "Recording a conversation with $($voices -join ' and ')"
$lines = for ($i = 0; $i -lt $sentences.Count; $i++) {
    $speaker = $i % $voices.Count
    $text = $sentences[$i]
    $file = 'line-{0:00}.wav' -f ($i + 1)
    $numbers = [ClipForgeVoice]::Speak($voices[$speaker], $text, (Join-Path $folder $file))
    $words = for ($n = 0; $n -lt $numbers.Count; $n += 3) {
        @{ start_ms = $numbers[$n]; text = $text.Substring($numbers[$n + 1], $numbers[$n + 2]) }
    }
    @{ file = $file; speaker = $speaker; text = $text; words = @($words) }
}
$content = @{ voices = $voices; lines = @($lines) } | ConvertTo-Json -Depth 6
[IO.File]::WriteAllText((Join-Path $folder 'lines.json'), $content)
Write-Good "$($sentences.Count) sentences"

Write-Title 'Testing the speech models'
Push-Location -LiteralPath $BackendRoot
try { & $PythonExe -m clipforge.tools.check_ai @args }
finally { Pop-Location }
exit $LASTEXITCODE
