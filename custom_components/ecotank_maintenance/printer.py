"""Minimal IPP client for printing a test page, stdlib only.

No Home Assistant imports here on purpose: this module is plain sync code
that the integration runs in the executor, and it can be unit-tested
against a mock printer without HA installed.

Most Epson EcoTank models accept ``image/jpeg`` over IPP/AirPrint, so the
JPEG page is sent directly. Budget models without AirPrint (e.g. ET-1810)
accept only ``image/pwg-raster`` (and Epson ESC/P-R), so PWG Raster is
generated for them. CUPS queues accept ``application/pdf`` and convert it,
so for a ``/printers/<queue>`` path the PDF is preferred.
"""

from __future__ import annotations

import http.client
import re
import ssl
import struct
from dataclasses import dataclass, field

# IPP operation ids
OP_PRINT_JOB = 0x0002
OP_GET_PRINTER_ATTRIBUTES = 0x000B

# IPP attribute group tags
GROUP_OPERATION = 0x01
GROUP_JOB = 0x02
GROUP_END = 0x03

# IPP value tags
TAG_INTEGER = 0x21
TAG_BOOLEAN = 0x22
TAG_ENUM = 0x23
TAG_URI = 0x45
TAG_CHARSET = 0x47
TAG_LANGUAGE = 0x48
TAG_MIME = 0x49
TAG_KEYWORD = 0x44
TAG_NAME = 0x42

STATUS_NAMES = {
    0x0000: "successful-ok",
    0x0001: "successful-ok-ignored-or-substituted-attributes",
    0x0002: "successful-ok-conflicting-attributes",
    0x0400: "client-error-bad-request",
    0x0401: "client-error-forbidden",
    0x0402: "client-error-not-authenticated",
    0x0403: "client-error-not-authorized",
    0x0404: "client-error-not-possible",
    0x0405: "client-error-timeout",
    0x0406: "client-error-not-found",
    0x040A: "client-error-document-format-not-supported",
    0x040B: "client-error-attributes-or-values-not-supported",
    0x040E: "client-error-conflicting-attributes",
    0x0500: "server-error-internal-error",
    0x0501: "server-error-operation-not-supported",
    0x0502: "server-error-service-unavailable",
    0x0503: "server-error-version-not-supported",
    0x0504: "server-error-device-error",
    0x0505: "server-error-temporary-error",
    0x0506: "server-error-not-accepting-jobs",
    0x0507: "server-error-busy",
    0x0509: "server-error-multiple-document-jobs-not-supported",
}

HOST_RE = re.compile(r"^[A-Za-z0-9._-]+$")
PATH_RE = re.compile(r"^/[A-Za-z0-9._/-]*$")


class PrinterError(Exception):
    """Base class for printer communication errors."""


class CannotConnect(PrinterError):
    """The printer could not be reached or did not answer IPP."""


class UnsupportedFormat(PrinterError):
    """The printer accepts none of JPEG, PDF or PWG Raster."""


@dataclass
class PrinterInfo:
    """What Get-Printer-Attributes told us."""

    model: str = "Unknown printer"
    state: int | str = "?"
    state_reasons: list[str] = field(default_factory=list)
    accepting_jobs: bool | str = "?"
    formats: list[str] = field(default_factory=list)
    resolutions: list[int] = field(default_factory=list)

    def pwg_dpi(self) -> int:
        """Raster resolution to send: printer-supported, capped at 360."""
        supported = [r for r in self.resolutions if 72 <= r <= 360]
        if 300 in supported:
            return 300
        return max(supported) if supported else 300

    def chosen_format(self, path: str) -> str | None:
        """Document format we would send to this printer, or None.

        JPEG first for a bare EcoTank (its native IPP format), then PWG
        Raster for models without AirPrint; PDF first for a CUPS queue,
        where conversion is the good path.
        """
        order = ("image/jpeg", "image/pwg-raster", "application/pdf")
        if path.startswith("/printers/"):
            order = ("application/pdf", "image/jpeg", "image/pwg-raster")
        for fmt in order:
            if fmt in self.formats:
                return fmt
        return None

    def describe(self) -> str:
        reasons = ", ".join(self.state_reasons) or "none"
        return (
            f"{self.model}: state {self.state} (reasons: {reasons}, "
            f"accepting jobs: {self.accepting_jobs}), "
            f"formats: {', '.join(self.formats) or 'not reported'}"
        )


@dataclass
class PrintResult:
    """Outcome of an accepted Print-Job."""

    job_id: int | str
    document_format: str
    status: int

    def describe(self) -> str:
        return (
            f"job {self.job_id} accepted "
            f"({describe_status(self.status)}, {self.document_format})"
        )


def _encode_attr(tag: int, name: str, value) -> bytes:
    if isinstance(value, bool):
        raw = b"\x01" if value else b"\x00"
    elif isinstance(value, int):
        raw = struct.pack(">i", value)
    else:
        raw = str(value).encode("utf-8")
    name_b = name.encode("utf-8")
    return (
        bytes([tag])
        + struct.pack(">H", len(name_b))
        + name_b
        + struct.pack(">H", len(raw))
        + raw
    )


def _build_request(
    operation: int,
    printer_uri: str,
    job_attrs: list | None = None,
    document: bytes = b"",
    document_format: str | None = None,
    version: tuple[int, int] = (2, 0),
    requested_attributes: bool = True,
) -> bytes:
    parts = [
        struct.pack(">BBHI", version[0], version[1], operation, 1),
        bytes([GROUP_OPERATION]),
        _encode_attr(TAG_CHARSET, "attributes-charset", "utf-8"),
        _encode_attr(TAG_LANGUAGE, "attributes-natural-language", "en"),
        _encode_attr(TAG_URI, "printer-uri", printer_uri),
        _encode_attr(TAG_NAME, "requesting-user-name", "Home Assistant"),
    ]
    if operation == OP_GET_PRINTER_ATTRIBUTES and requested_attributes:
        wanted = [
            "printer-make-and-model",
            "printer-state",
            "printer-state-reasons",
            "printer-is-accepting-jobs",
            "document-format-supported",
            "printer-resolution-supported",
        ]
        for i, name in enumerate(wanted):
            # Additional values of a 1setOf attribute carry an empty name.
            parts.append(
                _encode_attr(
                    TAG_KEYWORD, "requested-attributes" if i == 0 else "", name
                )
            )
    if operation == OP_PRINT_JOB:
        parts.append(_encode_attr(TAG_NAME, "job-name", "EcoTank weekly colour test"))
        # Let the printer ignore job attributes it does not support.
        parts.append(_encode_attr(TAG_BOOLEAN, "ipp-attribute-fidelity", False))
        if document_format:
            parts.append(_encode_attr(TAG_MIME, "document-format", document_format))
        if job_attrs:
            parts.append(bytes([GROUP_JOB]))
            for tag, name, value in job_attrs:
                parts.append(_encode_attr(tag, name, value))
    parts.append(bytes([GROUP_END]))
    return b"".join(parts) + document


def _parse_response(data: bytes) -> tuple[int, dict[str, list]]:
    """Return (status_code, {attribute_name: [values]}) from an IPP response."""
    if len(data) < 8:
        raise ValueError(f"response too short to be IPP ({len(data)} bytes)")
    status = struct.unpack(">H", data[2:4])[0]
    attrs: dict[str, list] = {}
    pos = 8
    current_name: str | None = None
    while pos < len(data):
        tag = data[pos]
        pos += 1
        if tag == GROUP_END:
            break
        if tag < 0x10:  # delimiter group tag
            current_name = None
            continue
        if pos + 2 > len(data):
            break
        name_len = struct.unpack(">H", data[pos : pos + 2])[0]
        pos += 2
        name = data[pos : pos + name_len].decode("utf-8", "replace")
        pos += name_len
        if pos + 2 > len(data):
            break
        value_len = struct.unpack(">H", data[pos : pos + 2])[0]
        pos += 2
        raw = data[pos : pos + value_len]
        pos += value_len
        if name:
            current_name = name
        if current_name is None:
            continue
        if tag in (TAG_INTEGER, TAG_ENUM) and len(raw) == 4:
            value = struct.unpack(">i", raw)[0]
        elif tag == TAG_BOOLEAN and len(raw) == 1:
            value = bool(raw[0])
        elif tag == 0x32 and len(raw) == 9:  # resolution
            x_res, _y_res = struct.unpack(">ii", raw[:8])
            value = x_res if raw[8] == 3 else round(x_res * 2.54)  # dpi or dpcm
        elif tag == 0x31:  # dateTime, keep a placeholder
            value = "<datetime>"
        else:
            value = raw.decode("utf-8", "replace")
        attrs.setdefault(current_name, []).append(value)
    return status, attrs


def describe_status(status: int) -> str:
    return f"0x{status:04x} {STATUS_NAMES.get(status, 'unknown status')}"


class IppPrinter:
    """Sync IPP client for one printer/queue. Run methods in an executor."""

    def __init__(
        self,
        host: str,
        port: int = 631,
        path: str = "/ipp/print",
        scheme: str = "http",
        timeout: float = 25,
    ) -> None:
        if not HOST_RE.match(host or ""):
            raise ValueError(f"Invalid host: {host!r}")
        if not PATH_RE.match(path or ""):
            raise ValueError(f"Invalid IPP path: {path!r}")
        self.host = host
        self.port = int(port)
        self.path = path
        self.scheme = scheme
        self.timeout = timeout

    @property
    def uri(self) -> str:
        return f"ipp://{self.host}:{self.port}{self.path}"

    def _post(self, payload: bytes, scheme: str | None = None) -> tuple[int, dict[str, list]]:
        if (scheme or self.scheme) == "https":
            # Printers use self-signed certificates; this is a LAN device
            # the user configured explicitly, so verification is impossible.
            context = ssl._create_unverified_context()
            conn: http.client.HTTPConnection = http.client.HTTPSConnection(
                self.host, self.port, timeout=self.timeout, context=context
            )
        else:
            conn = http.client.HTTPConnection(
                self.host, self.port, timeout=self.timeout
            )
        try:
            conn.request(
                "POST",
                self.path,
                body=payload,
                headers={
                    "Content-Type": "application/ipp",
                    "Content-Length": str(len(payload)),
                },
            )
            response = conn.getresponse()
            body = response.read()
        except OSError as exc:
            raise CannotConnect(
                f"Could not reach printer at {self.host}:{self.port}{self.path}: {exc}"
            ) from exc
        finally:
            conn.close()
        if response.status >= 400:
            raise CannotConnect(f"Printer returned HTTP {response.status}")
        try:
            return _parse_response(body)
        except ValueError as exc:
            raise CannotConnect(f"Invalid IPP response: {exc}") from exc

    def check(self) -> PrinterInfo:
        """Ask the printer what it is and which formats it accepts.

        Some budget printers only speak IPP 1.1, or reject a
        requested-attributes filter naming attributes they do not know,
        so fall back through simpler request shapes before giving up.
        """
        attempts = [
            (scheme, version, requested)
            for scheme in (self.scheme, "https" if self.scheme == "http" else "http")
            for version, requested in [
                ((2, 0), True),
                ((1, 1), True),
                ((2, 0), False),
                ((1, 1), False),
            ]
        ]
        last_error: Exception | None = None
        status, attrs = 0, {}
        for scheme, version, requested in attempts:
            try:
                status, attrs = self._post(
                    _build_request(
                        OP_GET_PRINTER_ATTRIBUTES,
                        self.uri,
                        version=version,
                        requested_attributes=requested,
                    ),
                    scheme=scheme,
                )
            except CannotConnect as exc:
                last_error = exc
                continue
            if status <= 0x00FF:
                # Remember the transport that worked for the print job.
                self.scheme = scheme
                break
            last_error = CannotConnect(
                f"Get-Printer-Attributes failed: {describe_status(status)}"
            )
        else:
            raise last_error or CannotConnect("Get-Printer-Attributes failed")
        return PrinterInfo(
            model=str(attrs.get("printer-make-and-model", ["Unknown printer"])[0]),
            state=attrs.get("printer-state", ["?"])[0],
            state_reasons=[str(r) for r in attrs.get("printer-state-reasons", [])],
            accepting_jobs=attrs.get("printer-is-accepting-jobs", ["?"])[0],
            formats=[
                str(f).lower() for f in attrs.get("document-format-supported", [])
            ],
            resolutions=[
                int(r)
                for r in attrs.get("printer-resolution-supported", [])
                if isinstance(r, int)
            ],
        )

    def print_page(self, document_for_format) -> PrintResult:
        """Print the test page in a format the printer accepts.

        ``document_for_format(fmt, dpi)`` returns the page bytes for the
        chosen format, so only the needed rendering is generated.
        """
        info = self.check()
        doc_format = info.chosen_format(self.path)
        if doc_format is None:
            raise UnsupportedFormat(
                "Printer accepts none of image/jpeg, application/pdf or "
                "image/pwg-raster "
                f"(formats: {', '.join(info.formats) or 'not reported'}). "
                "Point this integration at a CUPS queue instead."
            )
        document = document_for_format(doc_format, info.pwg_dpi())

        job_attrs = [
            (TAG_KEYWORD, "media", "iso_a4_210x297mm"),
            (TAG_KEYWORD, "print-color-mode", "color"),
            (TAG_ENUM, "print-quality", 4),  # normal
            (TAG_KEYWORD, "sides", "one-sided"),
            (TAG_INTEGER, "copies", 1),
            (TAG_KEYWORD, "print-scaling", "fit"),
        ]
        payload = _build_request(
            OP_PRINT_JOB, self.uri, job_attrs, document, document_format=doc_format
        )
        status, attrs = self._post(payload)
        if status > 0x00FF:
            raise PrinterError(f"Printer rejected the job: {describe_status(status)}")
        return PrintResult(
            job_id=attrs.get("job-id", ["?"])[0],
            document_format=doc_format,
            status=status,
        )
