import { useCallback, useEffect, useRef, useState } from 'react'

import type { VoiceNote } from './api'

/** research.md R9: first supported type wins; Safari only records audio/mp4. */
const MIME_TYPES = ['audio/webm;codecs=opus', 'audio/webm', 'audio/mp4', 'audio/ogg']
export const MAX_SECONDS = 15
const TICK_MS = 250

export type RecorderState =
  | { status: 'idle' }
  | { status: 'recording'; secondsLeft: number }
  | { status: 'error'; reason: 'denied' | 'unsupported' }

export function pickMimeType(): string | undefined {
  return MIME_TYPES.find((type) => MediaRecorder.isTypeSupported(type))
}

/**
 * Record one voice note of at most MAX_SECONDS. Stops by itself at the limit, measures the
 * duration and always releases the microphone.
 */
export function useRecorder(onRecorded: (note: VoiceNote) => void) {
  const [state, setState] = useState<RecorderState>({ status: 'idle' })
  const recorderRef = useRef<MediaRecorder | null>(null)
  const timersRef = useRef<{ tick?: number; limit?: number }>({})
  const onRecordedRef = useRef(onRecorded)
  useEffect(() => {
    onRecordedRef.current = onRecorded
  }, [onRecorded])

  const clearTimers = () => {
    window.clearInterval(timersRef.current.tick)
    window.clearTimeout(timersRef.current.limit)
    timersRef.current = {}
  }

  const stop = useCallback(() => {
    if (recorderRef.current?.state === 'recording') recorderRef.current.stop()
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
    const chunks: Blob[] = []
    const startedAt = Date.now()
    recorder.ondataavailable = (event) => {
      if (event.data.size > 0) chunks.push(event.data)
    }
    recorder.onstop = () => {
      clearTimers()
      stream.getTracks().forEach((track) => {
        track.stop()
      })
      recorderRef.current = null
      setState({ status: 'idle' })
      const durationMs = Math.min(Date.now() - startedAt, MAX_SECONDS * 1000)
      const type = recorder.mimeType || mimeType || 'audio/webm'
      onRecordedRef.current({ audio: new Blob(chunks, { type }), durationMs })
    }
    recorderRef.current = recorder
    recorder.start()
    setState({ status: 'recording', secondsLeft: MAX_SECONDS })
    timersRef.current = {
      tick: window.setInterval(() => {
        const left = Math.max(0, MAX_SECONDS - Math.floor((Date.now() - startedAt) / 1000))
        setState({ status: 'recording', secondsLeft: left })
      }, TICK_MS),
      limit: window.setTimeout(stop, MAX_SECONDS * 1000),
    }
  }, [stop])

  // Leaving the page mid-recording must release the microphone.
  useEffect(
    () => () => {
      clearTimers()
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

  return { state, start, stop }
}
