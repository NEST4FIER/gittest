package main

// evm.go: the few EVM and FIRC amount helpers the wrap endpoints need, without outside libraries.
//
// keccak256 is Ethereum's hash (the original Keccak padding, not SHA3-256's). It is only used for
// EIP-55 address checksums, which catch a mistyped address before wFIER is minted to it.

import (
	"encoding/binary"
	"errors"
	"fmt"
	"math/bits"
	"regexp"
	"strconv"
	"strings"
)

var keccakRC = [24]uint64{
	0x0000000000000001, 0x0000000000008082, 0x800000000000808a, 0x8000000080008000,
	0x000000000000808b, 0x0000000080000001, 0x8000000080008081, 0x8000000000008009,
	0x000000000000008a, 0x0000000000000088, 0x0000000080008009, 0x000000008000000a,
	0x000000008000808b, 0x800000000000008b, 0x8000000000008089, 0x8000000000008003,
	0x8000000000008002, 0x8000000000000080, 0x000000000000800a, 0x800000008000000a,
	0x8000000080008081, 0x8000000000008080, 0x0000000080000001, 0x8000000080008008,
}

var keccakRotc = [24]int{1, 3, 6, 10, 15, 21, 28, 36, 45, 55, 2, 14, 27, 41, 56, 8, 25, 43, 62, 18, 39, 61, 20, 44}

var keccakPiln = [24]int{10, 7, 11, 17, 18, 3, 5, 16, 8, 21, 24, 4, 15, 23, 19, 13, 12, 2, 20, 14, 22, 9, 6, 1}

// keccakF is the Keccak-f[1600] permutation.
func keccakF(st *[25]uint64) {
	var bc [5]uint64
	for round := 0; round < 24; round++ {
		for i := 0; i < 5; i++ { // theta
			bc[i] = st[i] ^ st[i+5] ^ st[i+10] ^ st[i+15] ^ st[i+20]
		}
		for i := 0; i < 5; i++ {
			t := bc[(i+4)%5] ^ bits.RotateLeft64(bc[(i+1)%5], 1)
			for j := 0; j < 25; j += 5 {
				st[j+i] ^= t
			}
		}
		t := st[1] // rho and pi
		for i := 0; i < 24; i++ {
			j := keccakPiln[i]
			bc[0] = st[j]
			st[j] = bits.RotateLeft64(t, keccakRotc[i])
			t = bc[0]
		}
		for j := 0; j < 25; j += 5 { // chi
			for i := 0; i < 5; i++ {
				bc[i] = st[j+i]
			}
			for i := 0; i < 5; i++ {
				st[j+i] ^= ^bc[(i+1)%5] & bc[(i+2)%5]
			}
		}
		st[0] ^= keccakRC[round] // iota
	}
}

func keccak256(data []byte) [32]byte {
	const rate = 136 // bytes per block for a 256-bit output
	var st [25]uint64
	absorb := func(block []byte) {
		for i := 0; i < rate/8; i++ {
			st[i] ^= binary.LittleEndian.Uint64(block[i*8:])
		}
		keccakF(&st)
	}
	for len(data) >= rate {
		absorb(data[:rate])
		data = data[rate:]
	}
	var last [rate]byte
	copy(last[:], data)
	last[len(data)] ^= 0x01 // Keccak padding (SHA3-256 would use 0x06)
	last[rate-1] ^= 0x80
	absorb(last[:])
	var out [32]byte
	for i := 0; i < 4; i++ {
		binary.LittleEndian.PutUint64(out[i*8:], st[i])
	}
	return out
}

var reEVMAddr = regexp.MustCompile(`^0x[0-9a-fA-F]{40}$`)

// evmChecksum writes an address (40 hex digits, any case) the EIP-55 way: a letter is a capital
// when the matching half-byte of keccak256(the address in small letters) is 8 or more.
func evmChecksum(hex40 string) string {
	lower := strings.ToLower(hex40)
	h := keccak256([]byte(lower))
	out := []byte(lower)
	for i, c := range out {
		nibble := h[i/2] >> 4
		if i%2 == 1 {
			nibble = h[i/2] & 0x0f
		}
		if c >= 'a' && c <= 'f' && nibble >= 8 {
			out[i] = c - 'a' + 'A'
		}
	}
	return "0x" + string(out)
}

// parseEVMAddress takes a Base address only exactly as its EIP-55 checksum writes it, so a typing
// mistake is caught before wFIER is minted to an address nobody has.
func parseEVMAddress(s string) (string, error) {
	s = strings.TrimSpace(s)
	if !reEVMAddr.MatchString(s) {
		return "", errors.New("That isn't a Base address. It starts with 0x and has 40 more letters and digits.")
	}
	want := evmChecksum(s[2:])
	if s[2:] != want[2:] {
		if lower := strings.ToLower(s); s == lower || s == "0x"+strings.ToUpper(s[2:]) {
			return "", errors.New("Copy your address exactly as MetaMask or BaseScan shows it, with its capital letters: they let this page catch a typing mistake.")
		}
		return "", errors.New("This address has a typing mistake (its capital letters don't add up). Copy it again from your wallet.")
	}
	if strings.Trim(s[2:], "0") == "" {
		return "", errors.New("That is the zero address. wFIER can't be sent there.")
	}
	return want, nil
}

var reFIRC = regexp.MustCompile(`^[0-9]{1,8}(\.[0-9]{1,8})?$`)

const satsPerFIRC = 100_000_000

// maxFIRCSats is all the FIRC there will ever be (84 million).
const maxFIRCSats = 84_000_000 * satsPerFIRC

// parseFIRC reads an amount like "12.5" into satoshis, exactly (no floating point).
func parseFIRC(s string) (int64, error) {
	s = strings.TrimSpace(s)
	if !reFIRC.MatchString(s) {
		return 0, errors.New("Enter the amount as a number of FIRC, like 12.5 (at most 8 digits after the point).")
	}
	whole, frac, _ := strings.Cut(s, ".")
	w, _ := strconv.ParseInt(whole, 10, 64)
	f, _ := strconv.ParseInt((frac + "00000000")[:8], 10, 64)
	sats := w*satsPerFIRC + f
	if sats <= 0 || sats > maxFIRCSats {
		return 0, errors.New("Enter an amount more than 0 and no more than 84,000,000 FIRC.")
	}
	return sats, nil
}

// formatFIRC writes satoshis as FIRC with all 8 decimals, the way a wallet should send it.
func formatFIRC(sats int64) string {
	return fmt.Sprintf("%d.%08d", sats/satsPerFIRC, sats%satsPerFIRC)
}
