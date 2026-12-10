// Офлайн-рендер MIDI на встроенных инструментах macOS (банк General MIDI gs_instruments.dls).
// AVAudioEngine в ручном режиме (offline), 48 кГц стерео; по сэмплеру на дорожку; общий реверб Large Hall.
//
//   swift video/render_music.swift music.mid out.caf [секунды]
//
// Дорожки .mid (SMF type 1, без темповой): 0 фортепиано, 1 струнные, 2 челеста, 3 арфа, 4 ударные (канал 10).
import AVFoundation
import AudioToolbox

let args = CommandLine.arguments
guard args.count >= 3 else { print("usage: render_music.swift in.mid out.caf [seconds]"); exit(2) }
let midURL = URL(fileURLWithPath: args[1])
let outURL = URL(fileURLWithPath: args[2])
let seconds = args.count > 3 ? Double(args[3])! : 125.0
let dls = URL(fileURLWithPath: "/System/Library/Components/CoreAudio.component/Contents/Resources/gs_instruments.dls")

let engine = AVAudioEngine()
let format = AVAudioFormat(standardFormatWithSampleRate: 48000, channels: 2)!
let submix = AVAudioMixerNode()
let reverb = AVAudioUnitReverb()
reverb.loadFactoryPreset(.largeHall)
reverb.wetDryMix = 24
engine.attach(submix)
engine.attach(reverb)

// (программа GM, банк, громкость дорожки)
let melodic = UInt8(kAUSampler_DefaultMelodicBankMSB)
let percussion = UInt8(kAUSampler_DefaultPercussionBankMSB)
let parts: [(UInt8, UInt8, Float)] = [(0, melodic, 1.0), (48, melodic, 0.55), (8, melodic, 0.7), (46, melodic, 0.6), (0, percussion, 0.6)]
var samplers: [AVAudioUnitSampler] = []
for (program, bank, vol) in parts {
    let s = AVAudioUnitSampler()
    engine.attach(s)
    engine.connect(s, to: submix, format: format)
    try s.loadSoundBankInstrument(at: dls, program: program, bankMSB: bank, bankLSB: UInt8(kAUSampler_DefaultBankLSB))
    s.volume = vol
    samplers.append(s)
}
engine.connect(submix, to: reverb, format: format)
engine.connect(reverb, to: engine.mainMixerNode, format: format)

try engine.enableManualRenderingMode(.offline, format: format, maximumFrameCount: 1024)
let sequencer = AVAudioSequencer(audioEngine: engine)
try sequencer.load(from: midURL, options: [])
for (i, track) in sequencer.tracks.enumerated() where i < samplers.count {
    track.destinationAudioUnit = samplers[i]
}
try engine.start()
sequencer.prepareToPlay()
try sequencer.start()

let file = try AVAudioFile(forWriting: outURL, settings: engine.manualRenderingFormat.settings)
let buffer = AVAudioPCMBuffer(pcmFormat: engine.manualRenderingFormat, frameCapacity: engine.manualRenderingMaximumFrameCount)!
let total = AVAudioFramePosition(seconds * 48000)
while engine.manualRenderingSampleTime < total {
    let left = AVAudioFrameCount(total - engine.manualRenderingSampleTime)
    let n = min(buffer.frameCapacity, left)
    let status = try engine.renderOffline(n, to: buffer)
    switch status {
    case .success: try file.write(from: buffer)
    case .insufficientDataFromInputNode, .cannotDoInCurrentContext: continue
    case .error: print("render error"); exit(1)
    @unknown default: exit(1)
    }
}
sequencer.stop()
engine.stop()
print("rendered \(seconds) s, tracks: \(sequencer.tracks.count) → \(outURL.path)")
