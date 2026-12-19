"""Pure-python SPI master for /dev/spidevN.M.

python3-spidev is not installed on the robot image and installing it
needs root, so the handful of ioctls the LCD needs are issued directly.
The API mirrors the small part of spidev.SpiDev the panel driver uses:
open on construction, max_speed_hz / mode / bits_per_word attributes
that apply immediately, writebytes(), close().
"""
from __future__ import annotations

import ctypes
import fcntl
import os
import struct

# linux/spi/spidev.h (verified against the robot's headers:
# gcc on /usr/include/linux/spi/spidev.h -> SPI_IOC_MESSAGE(1)=0x40206b00,
# sizeof(struct spi_ioc_transfer)=32)
SPI_IOC_WR_MODE = 0x40016B01
SPI_IOC_WR_BITS_PER_WORD = 0x40016B03
SPI_IOC_WR_MAX_SPEED_HZ = 0x40046B04
SPI_IOC_MESSAGE_1 = 0x40206B00

_CHUNK = 4096


class SpiError(RuntimeError):
    """Raised when the SPI device cannot be opened or configured."""


class SpiDev:
    """Minimal spidev.SpiDev work-alike (write-only master)."""

    def __init__(self, bus: int = 0, device: int = 0, path: str | None = None):
        self.path = path or f"/dev/spidev{bus}.{device}"
        try:
            self._fd = os.open(self.path, os.O_RDWR)
        except OSError as exc:
            raise SpiError(f"cannot open {self.path}: {exc}") from exc
        self._mode = 0
        self._bits_per_word = 8
        self._max_speed_hz = 1_000_000
        self._apply()

    # --- configuration (applies on assignment, like spidev) ---
    def _apply(self) -> None:
        fcntl.ioctl(self._fd, SPI_IOC_WR_MODE,
                    struct.pack("B", self._mode))
        fcntl.ioctl(self._fd, SPI_IOC_WR_BITS_PER_WORD,
                    struct.pack("B", self._bits_per_word))
        fcntl.ioctl(self._fd, SPI_IOC_WR_MAX_SPEED_HZ,
                    struct.pack("I", int(self._max_speed_hz)))

    @property
    def mode(self) -> int:
        return self._mode

    @mode.setter
    def mode(self, value: int) -> None:
        self._mode = int(value) & 0x07
        fcntl.ioctl(self._fd, SPI_IOC_WR_MODE,
                    struct.pack("B", self._mode))

    @property
    def bits_per_word(self) -> int:
        return self._bits_per_word

    @bits_per_word.setter
    def bits_per_word(self, value: int) -> None:
        self._bits_per_word = int(value)
        fcntl.ioctl(self._fd, SPI_IOC_WR_BITS_PER_WORD,
                    struct.pack("B", self._bits_per_word))

    @property
    def max_speed_hz(self) -> int:
        return self._max_speed_hz

    @max_speed_hz.setter
    def max_speed_hz(self, value: int) -> None:
        self._max_speed_hz = int(value)
        fcntl.ioctl(self._fd, SPI_IOC_WR_MAX_SPEED_HZ,
                    struct.pack("I", int(self._max_speed_hz)))

    # --- transfer ---
    def writebytes2(self, data) -> None:
        """Write bytes as ONE SPI message, CS held across chunks.

        Mirrors spidev.writebytes2: the 4096-byte blocks go out as
        transfers of a single SPI_IOC_MESSAGE(n) with cs_change=0,
        so chip-select never toggles mid-frame.
        """
        payload = bytes(data)
        chunks = [payload[s:s + _CHUNK]
                  for s in range(0, len(payload), _CHUNK)] or [b""]
        buffers = []
        transfers = b""
        for chunk in chunks:
            tx_buf = (ctypes.c_ubyte * len(chunk)).from_buffer_copy(chunk)
            rx_buf = (ctypes.c_ubyte * len(chunk))()
            buffers.append((tx_buf, rx_buf))
            transfers += struct.pack(
                "QQIIHBBBBBB",
                ctypes.addressof(tx_buf),
                ctypes.addressof(rx_buf),
                len(chunk),
                int(self._max_speed_hz),
                0,                  # delay_usecs
                self._bits_per_word,
                0,                  # cs_change: hold CS between chunks
                0,                  # tx_nbits
                0,                  # rx_nbits
                0,                  # word_delay_usecs
                0,                  # pad
            )
        # SPI_IOC_MESSAGE(n) = _IOW('k', 0, char[32*n])
        request = 0x40006B00 | (len(transfers) << 16)
        buf = ctypes.create_string_buffer(transfers, len(transfers))
        fcntl.ioctl(self._fd, request, buf)

    def writebytes(self, data) -> None:
        """Write bytes to the bus (chunked like the vendor driver)."""
        payload = bytes(data)
        for start in range(0, len(payload), _CHUNK):
            chunk = payload[start:start + _CHUNK]
            tx_buf = (ctypes.c_ubyte * len(chunk)).from_buffer_copy(chunk)
            rx_buf = (ctypes.c_ubyte * len(chunk))()
            transfer = struct.pack(
                "QQIIHBBBBBB",
                ctypes.addressof(tx_buf),
                ctypes.addressof(rx_buf),
                len(chunk),
                int(self._max_speed_hz),
                0,                  # delay_usecs
                self._bits_per_word,
                0,                  # cs_change
                0,                  # tx_nbits
                0,                  # rx_nbits
                0,                  # word_delay_usecs
                0,                  # pad
            )
            fcntl.ioctl(self._fd, SPI_IOC_MESSAGE_1, transfer)

    def close(self) -> None:
        fd = getattr(self, "_fd", None)
        if fd is not None:
            os.close(fd)
            self._fd = None

    def __enter__(self) -> "SpiDev":
        return self

    def __exit__(self, *exc) -> None:
        self.close()
