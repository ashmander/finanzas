import { useCallback, useEffect, useRef, useState } from 'react'

import type { VoiceNote } from './api'

/** research.md R9: first supported type wins; Safari only records audio/mp4. */
const MIME_TYPES = ['audio/webm;codecs=opus', 'audio/webm', 'audio/mp4', 'audio/ogg']
export const MAX_SECONDS = 15
/** spec 003 FR-020: shorter recordings are never sent. */
export const MIN_DURATION_MS = 1000
/**
 * spec 003 FR-020 / research.md R11: if the loudest RMS level of the recording never reaches
 * this, nobody spoke. Initial value, to calibrate with real notes.
 */
export const VOICE_SILENCE_RMS = 0.02
const TICK_MS = 250
const LEVEL_SAMPLE_MS = 50

export type RecorderState =
  | { status: 'idle' }
  | { status: 'recording'; secondsLeft: number }
  | { status: 'limit-reached' }
  | { status: 'no-voice' }
  | { status: 'error'; reason: 'denied' | 'unsupported' }

type EndReason = 'stop' | 'limit' | 'cancel'

export function pickMimeType(): string | undefined {
  return MIME_TYPES.find((type) => MediaRecorder.isTypeSupported(type))
}

interface LevelMeter {
  /** Loudest RMS so far; Infinity when the browser cannot measure (never blocks sending). */
  max: () => number
  close: () => void
}

/** Measure the microphone level with Web Audio, if the browser has it. */
function meterFor(stream: MediaStream): LevelMeter {
  const scope = window as Window & {
    AudioContext?: typeof AudioContext
    webkitAudioContext?: typeof AudioContext
  }
  const AudioContextClass = scope.AudioContext ?? scope.webkitAudioContext
  if (!AudioContextClass) return { max: () => Infinity, close: () => undefined }
  try {
    const context = new AudioContextClass()
    const analyser = context.createAnalyser()
    analyser.fftSize = 1024
    context.createMediaStreamSource(stream).connect(analyser)
    const samples = new Float32Array(analyser.fftSize)
    let loudest = 0
    // Created after `await getUserMedia`, the user gesture may have expired: some browsers
    // (iOS Safari) then start the context suspended and the analyser only reads zeros.
    // Try to resume it; samples count only while it runs, and with none it never blocks.
    let measured = false
    if (context.state === 'suspended') void context.resume().catch(() => undefined)
    const timer = window.setInterval(() => {
      if (context.state !== 'running') return
      analyser.getFloatTimeDomainData(samples)
      let sum = 0
      for (const sample of samples) sum += sample * sample
      loudest = Math.max(loudest, Math.sqrt(sum / samples.length))
      measured = true
    }, LEVEL_SAMPLE_MS)
    return {
      max: () => (measured ? loudest : Infinity),
      close: () => {
        window.clearInterval(timer)
        void context.close()
      },
    }
  } catch {
    // A broken Web Audio implementation must not block recording: just skip the check.
    return { max: () => Infinity, close: () => undefined }
  }
}

/**
 * Record one voice note of at most MAX_SECONDS and always release the microphone.
 * Nothing is sent (spec 003 US5) when the user cancels, when the note is shorter than
 * MIN_DURATION_MS or silent, or until the user decides after reaching the limit.
 */
export function useRecorder(onRecorded: (note: VoiceNote) => void) {
  const [state, setState] = useState<RecorderState>({ status: 'idle' })
  const recorderRef = useRef<MediaRecorder | null>(null)
  const timersRef = useRef<{ tick?: number; limit?: number }>({})
  const endReasonRef = useRef<EndReason>('stop')
  const pendingRef = useRef<VoiceNote | null>(null)
  const meterRef = useRef<LevelMeter | null>(null)
  const onRecordedRef = useRef(onRecorded)
  useEffect(() => {
    onRecordedRef.current = onRecorded
  }, [onRecorded])

  const clearTimers = () => {
    window.clearInterval(timersRef.current.tick)
    window.clearTimeout(timersRef.current.limit)
    timersRef.current = {}
  }

  const end = useCallback((reason: EndReason) => {
    if (recorderRef.current?.state !== 'recording') return
    endReasonRef.current = reason
    recorderRef.current.stop()
  }, [])

  const stop = useCallback(() => {
    end('stop')
  }, [end])

  const cancel = useCallback(() => {
    end('cancel')
  }, [end])

  /** After the limit: send what was recorded. */
  const send = useCallback(() => {
    const note = pendingRef.current
    pendingRef.current = null
    setState({ status: 'idle' })
    if (note) onRecordedRef.current(note)
  }, [])

  /** After the limit: drop it. */
  const discard = useCallback(() => {
    pendingRef.current = null
    setState({ status: 'idle' })
  }, [])

  const start = useCallback(async () => {
    // Both are missing outside a secure context (HTTPS or localhost).
    if (typeof MediaRecorder === 'undefined' || !('mediaDevices' in navigator)) {
      setState({ status: 'error', reason: 'unsupported' })
      return
    }
    let stream: MediaStream
    try {
      stream = await navigator.mediaDevices.getUserMedia({ audio: true })
    } catch {
      setState({ status: 'error', reason: 'denied' })
      return
    }
    const mimeType = pickMimeType()
    const recorder = new MediaRecorder(stream, {
      ...(mimeType ? { mimeType } : {}),
      audioBitsPerSecond: 32000,
    })
    const meter = meterFor(stream)
    meterRef.current = meter
    const chunks: Blob[] = []
    const startedAt = Date.now()
    pendingRef.current = null
    endReasonRef.current = 'stop'
    recorder.ondataavailable = (event) => {
      if (event.data.size > 0) chunks.push(event.data)
    }
    recorder.onstop = () => {
      clearTimers()
      const loudest = meter.max()
      meter.close()
      meterRef.current = null
      stream.getTracks().forEach((track) => {
        track.stop()
      })
      recorderRef.current = null
      const reason = endReasonRef.current
      const durationMs = Math.min(Date.now() - startedAt, MAX_SECONDS * 1000)
      if (reason === 'cancel') {
        setState({ status: 'idle' })
        return
      }
      if (durationMs < MIN_DURATION_MS || loudest < VOICE_SILENCE_RMS) {
        setState({ status: 'no-voice' })
        return
      }
      const type = recorder.mimeType || mimeType || 'audio/webm'
      const note = { audio: new Blob(chunks, { type }), durationMs }
      if (reason === 'limit') {
        pendingRef.current = note
        setState({ status: 'limit-reached' })
        return
      }
      setState({ status: 'idle' })
      onRecordedRef.current(note)
    }
    recorderRef.current = recorder
    recorder.start()
    setState({ status: 'recording', secondsLeft: MAX_SECONDS })
    timersRef.current = {
      tick: window.setInterval(() => {
        const left = Math.max(0, MAX_SECONDS - Math.floor((Date.now() - startedAt) / 1000))
        setState({ status: 'recording', secondsLeft: left })
      }, TICK_MS),
      limit: window.setTimeout(() => {
        end('limit')
      }, MAX_SECONDS * 1000),
    }
  }, [end])

  // Leaving the page mid-recording must release the microphone.
  useEffect(
    () => () => {
      clearTimers()
      meterRef.current?.close()
      const recorder = recorderRef.current
      if (recorder?.state === 'recording') {
        recorder.onstop = null
        recorder.stop()
        recorder.stream.getTracks().forEach((track) => {
          track.stop()
        })
      }
    },
    [],
  )

  return { state, start, stop, cancel, send, discard }
}
