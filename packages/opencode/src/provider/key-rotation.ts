import { Log } from "../util"

const log = Log.create({ service: "key-rotation" })

export interface ProviderKeyEntry {
  key: string
  index: number
  failures: number
  cooldownUntil: number
  lastFailure: number
}

export interface KeyRotationConfig {
  maxKeyFailures: number
  baseCooldownMs: number
  maxCooldownMs: number
  backoffMultiplier: number
}

const DEFAULT_KEY_ROTATION_CONFIG: KeyRotationConfig = {
  maxKeyFailures: 3,
  baseCooldownMs: 30_000,
  maxCooldownMs: 300_000,
  backoffMultiplier: 2,
}

// providerID -> Map<keyIndex, ProviderKeyEntry>
const keyStates = new Map<string, Map<number, ProviderKeyEntry>>()
let config: KeyRotationConfig = { ...DEFAULT_KEY_ROTATION_CONFIG }

export function configureKeyRotation(overrides: Partial<KeyRotationConfig>): void {
  config = { ...config, ...overrides }
}

export function getKeyRotationConfig(): KeyRotationConfig {
  return { ...config }
}

function getKeyState(providerID: string): Map<number, ProviderKeyEntry> {
  let state = keyStates.get(providerID)
  if (!state) {
    state = new Map()
    keyStates.set(providerID, state)
  }
  return state
}

export function registerKeys(providerID: string, keys: string[]): void {
  const state = getKeyState(providerID)
  for (let i = 0; i < keys.length; i++) {
    if (!state.has(i)) {
      state.set(i, {
        key: keys[i],
        index: i,
        failures: 0,
        cooldownUntil: 0,
        lastFailure: 0,
      })
    }
  }
  log.debug("registered keys for provider", { providerID, keyCount: keys.length })
}

export function getAvailableKey(providerID: string): { key: string; index: number } | undefined {
  const state = getKeyState(providerID)
  const now = Date.now()
  let best: { key: string; index: number; failures: number } | undefined

  for (const [index, entry] of state) {
    // Skip keys on cooldown
    if (now < entry.cooldownUntil) continue

    const failures = entry.failures
    if (best === undefined || failures < best.failures) {
      best = { key: entry.key, index, failures }
    }
  }

  if (best) {
    log.debug("selected key for provider", { providerID, keyIndex: best.index, failures: best.failures })
    return { key: best.key, index: best.index }
  }

  return undefined
}

export function recordKeyFailure(
  providerID: string,
  keyIndex: number,
  isRateLimit: boolean = false,
): void {
  const state = getKeyState(providerID)
  const entry = state.get(keyIndex)
  if (!entry) return

  entry.failures += 1
  entry.lastFailure = Date.now()

  if (isRateLimit || entry.failures >= config.maxKeyFailures) {
    const cooldownMs = Math.min(
      config.baseCooldownMs * Math.pow(config.backoffMultiplier, entry.failures - 1),
      config.maxCooldownMs,
    )
    entry.cooldownUntil = Date.now() + cooldownMs

    log.warn("key put on cooldown", {
      providerID,
      keyIndex,
      failures: entry.failures,
      cooldownMs,
      isRateLimit,
    })
  }
}

export function recordKeySuccess(providerID: string, keyIndex: number): void {
  const state = getKeyState(providerID)
  const entry = state.get(keyIndex)
  if (!entry) return

  entry.failures = Math.max(0, entry.failures - 1)
  if (entry.failures === 0) {
    entry.cooldownUntil = 0
  }
}

export function getAllKeysExhausted(providerID: string): boolean {
  const state = getKeyState(providerID)
  const now = Date.now()
  for (const entry of state.values()) {
    if (now >= entry.cooldownUntil && entry.failures < config.maxKeyFailures) {
      return false
    }
  }
  return true
}

export function getKeyInfo(providerID: string): Array<{ index: number; failures: number; cooldownUntil: number }> {
  const state = getKeyState(providerID)
  const now = Date.now()
  return Array.from(state.entries()).map(([index, entry]) => ({
    index,
    failures: entry.failures,
    cooldownUntil: entry.cooldownUntil,
    available: now >= entry.cooldownUntil && entry.failures < config.maxKeyFailures,
  }))
}

export function clearKeyState(providerID: string): void {
  keyStates.delete(providerID)
}

export function clearAllKeyStates(): void {
  keyStates.clear()
}

export function rotateToNextKey(
  providerID: string,
  currentIndex: number,
): { key: string; index: number } | undefined {
  const state = getKeyState(providerID)
  const indices = Array.from(state.keys()).sort((a, b) => a - b)
  const currentPos = indices.indexOf(currentIndex)

  for (let offset = 1; offset <= indices.length; offset++) {
    const nextIndex = indices[(currentPos + offset) % indices.length]
    const entry = state.get(nextIndex)
    if (entry && Date.now() >= entry.cooldownUntil && entry.failures < config.maxKeyFailures) {
      return { key: entry.key, index: nextIndex }
    }
  }

  return undefined
}
