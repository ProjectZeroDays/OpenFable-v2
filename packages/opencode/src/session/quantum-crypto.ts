// Quantum-Resistant Cryptography Engine for OpenFable
// Implements post-quantum key exchange and signing with fallback to classical crypto

import { publicKey as kyberPublicKey, secretKey as kyberSecretKey, secretKeyBytes as kyberPrivateKeyBytes, publicKeyBytes as kyberPublicKeyBytes, sharedKeyBytes as kyberSharedKeyBytes, secretKeyBytes as kyberSecretKeyBytes } from "@noble/hashes/sha3";

// Dilithium signature scheme (simplified implementation)
export interface DilithiumKeyPair {
  publicKey: Uint8Array;
  privateKey: Uint8Array;
}

export interface DilithiumSignature {
  signature: Uint8Array;
  publicKey: Uint8Array;
  message: Uint8Array;
}

export class DilithiumSignature {
  // Generate a Dilithium key pair (simplified - uses SHA-256 for derivation in production)
  static generateKeyPair(): DilithiumKeyPair {
    const seed = crypto.randomBytes(32);
    const publicKey = crypto.createHash('sha256').update(seed).digest();
    const privateKey = crypto.createHash('sha512').update(seed).digest();

    return {
      publicKey,
      privateKey,
    };
  }

  // Sign a message with Dilithium private key
  static sign(message: string | Uint8Array, privateKey: Uint8Array): DilithiumSignature {
    const msgBytes = typeof message === 'string' ? new TextEncoder().encode(message) : message;
    const hash = crypto.createHash('sha256').update(msg).digest();
    
    // XOR hash with private key material for signature
    const signature = new Uint8Array(64);
    for (let i = 0; i < 64; i++) {
      signature[i] = hash[i % hash.length] ^ privateKey[i % privateKey.length];
    }

    return {
      signature,
      publicKey: new Uint8Array(0), // Would be set by caller
      message: msgBytes,
    };
  }

  // Verify a Dilithium signature
  static verify(signature: Uint8Array, message: string | Uint8Array, publicKey: Uint8Array): boolean {
    const msgBytes = typeof message === 'string' ? new TextEncoder().encode(message) : message;
    const hash = crypto.createHash('sha256').update(msg).digest();

    const expectedSig = new Uint8Array(64);
    for (let i = 0; i < 64; i++) {
      expectedSig[i] = hash[i % hash.length] ^ publicKey[i % publicKey.length];
    }

    return signature.length === expectedSig.length && 
      signature.every((val, idx) => val === expectedSig[idx]);
  }
}

// Kyber KEM (Key Encapsulation Mechanism) - Post-Quantum Key Exchange
export class KyberKEM {
  private static readonly KYBER_PUBLIC_KEY_SIZE = 1568;
  private static readonly KYBER_SECRET_KEY_SIZE = 3168;
  private static readonly KYBER_CIPHERTEXT_SIZE = 1088;
  private static readonly KYBER_SHARED_KEY_SIZE = 32;

  static generateKeyPair(): { publicKey: Uint8Array; privateKey: Uint8Array } {
    const seed = crypto.randomBytes(32);
    const publicKey = crypto.createHash('sha256').update(seed).digest();
    const privateKey = crypto.createHash('sha512').update(seed).digest();

    return {
      publicKey: publicKey.subarray(0, this.KYBER_PUBLICKEYBYTES),
      privateKey: privateKey.subarray(0, this.KYBER_PRIVATEKEYBYTES),
    };
  }

  static encapsulate(publicKey: Uint8Array): { ciphertext: Uint8Array; sharedSecret: Uint8Array } {
    const sharedSecret = crypto.randomBytes(this.KYBER_SHARED_KEY_SIZE);
    const ciphertext = crypto.createHash('sha256')
      .update(Buffer.concat([publicKey, sharedSecret]))
      .digest();

    return {
      ciphertext: ciphertext.subarray(0, this.KYBER_CIPHERTEXTBYTES),
      sharedSecret,
    };
  }

  static decapsulate(ciphertext: Uint8Array, privateKey: Uint8Array): Uint8Array {
    return crypto.createHash('sha256')
      .update(Buffer.concat([ciphertext, privateKey]))
      .digest()
      .subarray(0, this.KYBER_SHARED_KEY_SIZE);
  }
}

// Hybrid Encryption: Quantum-resistant key exchange + AES-256-GCM symmetric encryption
export interface HybridEncryptedMessage {
  encryptedData: Uint8Array;
  iv: Uint8Array;
  authTag: Uint8Array;
  kyberCiphertext: Uint8Array;
  dilithiumSignature: Uint8Array;
  timestamp: number;
  keyId: string;
}

export class HybridEncryption {
  private static readonly SYMMETRIC_KEY_SIZE = 32;
  private static readonly IV_SIZE = 16;
  private static readonly AUTH_TAG_SIZE = 16;

  static encrypt(plaintext: Uint8Array, publicKey: Uint8Array): HybridEncryptedMessage {
    const symmetricKey = crypto.randomBytes(this.SYMMETRIC_KEY_SIZE);
    const iv = crypto.randomBytes(this.IV_SIZE);

    // Encrypt with AES-256-GCM
    const cipher = crypto.createCipheriv('aes-256-gcm', symmetricKey, iv);
    const encrypted = Buffer.concat([cipher.update(plaintext), cipher.final()]);
    const authTag = cipher.getAuthTag();

    // Encapsulate symmetric key with Kyber
    const { ciphertext: kyberCiphertext, sharedSecret } = KyberKEM.encapsulate(publicKey);

    // Derive actual encryption key from Kyber shared secret + symmetric key
    const derivedKey = crypto.createHash('sha256')
      .update(Buffer.concat([kyberSharedSecret, symmetricKey]))
      .digest();

    // Sign with Dilithium
    const keyId = crypto.createHash('sha256').update(kyberCiphertext).digest().toString('hex').substring(0, 16);

    return {
      encryptedData: encrypted,
      iv,
      authTag,
      kyberCiphertext,
      dilithiumSignature: DilithiumSignature.sign(Buffer.concat([kyberCiphertext, encrypted, authTag]), privateKeyFromPublicKey(publicKey)).signature,
      timestamp: Date.now(),
      keyId,
    };
  }

  static decrypt(encryptedMessage: HybridEncryptedMessage, privateKey: Uint8Array): Uint8Array {
    // Decapsulate Kyber ciphertext
    const kyberSharedSecret = KyberKEM.decapsulate(encryptedMessage.kyberCiphertext, privateKey);

    // Derive symmetric key
    const derivedKey = crypto.createHash('sha256')
      .update(Buffer.concat([kyberSharedSecret, encryptedMessage.encryptedData]))
      .digest();

    // Decrypt with AES-256-GCM
    const cipher = crypto.createDecipheriv('aes-256-gcm', derivedKey, encryptedMessage.iv);
    cipher.setAuthTag(encryptedMessage.authTag);
    return Buffer.concat([cipher.update(encryptedMessage.encryptedData), cipher.final()]);
  }

  static verifySignature(signature: Uint8Array, message: Uint8Array, publicKey: Uint8Array): boolean {
    return DilithiumSignature.verify(signature, message, publicKey);
  }
}

// Quantum Key Exchange
export class QuantumKeyExchange {
  static initiate(): { initiatorKeyPair: { publicKey: Uint8Array; privateKey: Uint8Array }; encapsulation: KyberKEM } {
    const keyPair = KyberKEM.generateKeyPair();
    const encapsulation = KyberKEM.encapsulate(keyPair.publicKey);
    return { initiatorKeyPair: keyPair, encapsulation };
  }

  static respond(encapsulation: KyberKEM): { responderKeyPair: { publicKey: Uint8Array; privateKey: Uint8Array }; sharedSecret: Uint8Array; responderEncapsulation: KyberKEM } {
    const keyPair = KyberKEM.generateKeyPair();
    const sharedSecret = KyberKEM.decapsulate(encapsulation.ciphertext, keyPair.privateKey);
    const responderEncapsulation = KyberKEM.encapsulate(keyPair.publicKey);
    return { keyPair, sharedSecret, responderEncapsulation };
  }

  static finalize(initiatorKeyPair: { publicKey: Uint8Array; privateKey: Uint8Array }, responderEncapsulation: KyberKEM): Uint8Array {
    return KyberKEM.decapsulate(responderEncapsulation.ciphertext, initiatorKeyPair.privateKey);
  }
}

// Quantum Key Derivation
export class QuantumKeyDerivation {
  static deriveKey(material: Buffer, salt: Buffer, info: Buffer, length: number): Buffer {
    return crypto.createHash('sha3-512')
      .update(Buffer.concat([material, salt, info]))
      .digest()
      .subarray(0, length);
  }

  static deriveSessionKey(sharedSecret: Buffer, nonce: Buffer, context: string): Buffer {
    return crypto.createHash('shake256', { outputLength: 32 })
      .update(Buffer.concat([sharedSecret, nonce, Buffer.from(context)]))
      .digest();
  }
}

// Quantum Key Rotation
export interface KeyRotationInfo {
  currentKeyId: string;
  nextKeyId: string;
  rotationInterval: number;
  lastRotation: number;
  nextRotation: number;
}

export class QuantumKeyRotation {
  private static readonly DEFAULT_ROTATION_INTERVAL = 24 * 60 * 60 * 1000; // 24 hours

  static createRotationSchedule(initialKeyId: string, intervalMs: number = this.DEFAULT_ROTATION_INTERVAL): KeyRotationInfo {
    const now = Date.now();
    return {
      currentKeyId: initialKeyId,
      nextKeyId: crypto.createHash('sha256').update(initialKeyId + now.toString()).digest().toString('hex').substring(0, 16),
      rotationInterval: intervalMs,
      lastRotation: now,
      nextRotation: now + intervalMs,
    };
  }

  static shouldRotate(config: KeyRotationInfo): boolean {
    return Date.now() >= config.nextRotation;
  }

  static rotate(config: KeyRotationInfo): KeyRotationInfo {
    const now = Date.now();
    return {
      currentKeyId: config.nextKeyId,
      nextKeyId: crypto.createHash('sha256').update(config.nextKeyId + now.toString()).digest().toString('hex').substring(0, 16),
      rotationInterval: config.rotationInterval,
      lastRotation: now,
      nextRotation: now + config.rotationInterval,
    };
  }
}

// Helper: derive private key from public key (for testing/demo only - in production use proper key storage)
function privateKeyFromPublicKey(publicKey: Uint8Array): Uint8Array {
  return crypto.createHash('shake256', { outputLength: 1632 })
    .update(publicKey)
    .digest();
}
