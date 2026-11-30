"""Create a synthetic detached RSA signature fixture without retaining private keys."""
from datetime import datetime, timedelta, timezone
from io import BytesIO
from pathlib import Path

from cryptography import x509
from cryptography.hazmat.primitives import hashes, serialization
from cryptography.hazmat.primitives.asymmetric import rsa
from cryptography.hazmat.primitives.serialization import pkcs7
from cryptography.x509.oid import NameOID
from pypdf import PdfWriter
from pypdf.generic import ArrayObject, ByteStringObject, DictionaryObject, NameObject, NumberObject, TextStringObject

target = Path(__file__).resolve().parents[1] / "src-tauri/tests/fixtures/signed-rsa.pdf"
writer = PdfWriter()
writer.add_blank_page(width=200, height=200)
signature = DictionaryObject({
    NameObject("/Type"): NameObject("/Sig"),
    NameObject("/Filter"): NameObject("/Adobe.PPKLite"),
    NameObject("/SubFilter"): NameObject("/adbe.pkcs7.detached"),
    NameObject("/ByteRange"): ArrayObject([NumberObject(0), NumberObject(1111111111), NumberObject(2222222222), NumberObject(3333333333)]),
    NameObject("/Contents"): ByteStringObject(bytes(8192)),
})
signature_reference = writer._add_object(signature)
field = DictionaryObject({NameObject("/FT"): NameObject("/Sig"), NameObject("/T"): TextStringObject("SyntheticTestSignature"), NameObject("/V"): signature_reference})
writer._root_object[NameObject("/AcroForm")] = DictionaryObject({NameObject("/Fields"): ArrayObject([writer._add_object(field)])})
stream = BytesIO()
writer.write(stream)
raw = stream.getvalue()
placeholder = b"<" + b"00" * 8192 + b">"
start = raw.index(placeholder)
end = start + len(placeholder)
range_placeholder = b"0 1111111111 2222222222 3333333333"
byte_range = f"0 {start:010d} {end:010d} {len(raw)-end:010d}".encode("ascii")
raw = raw.replace(range_placeholder, byte_range)
key = rsa.generate_private_key(public_exponent=65537, key_size=2048)
name = x509.Name([x509.NameAttribute(NameOID.COMMON_NAME, "HPNET synthetic test signer")])
now = datetime.now(timezone.utc)
certificate = x509.CertificateBuilder().subject_name(name).issuer_name(name).public_key(key.public_key()).serial_number(1).not_valid_before(now-timedelta(days=1)).not_valid_after(now+timedelta(days=3650)).sign(key, hashes.SHA256())
cms = pkcs7.PKCS7SignatureBuilder().set_data(raw[:start]+raw[end:]).add_signer(certificate, key, hashes.SHA256()).sign(serialization.Encoding.DER, [pkcs7.PKCS7Options.DetachedSignature, pkcs7.PKCS7Options.Binary])
assert len(cms) <= 8192
encoded = cms.hex().encode("ascii").ljust(8192 * 2, b"0")
signed = raw[:start+1] + encoded + raw[end-1:]
assert len(signed) == len(raw)
target.parent.mkdir(parents=True, exist_ok=True)
target.write_bytes(signed)
print(f"Wrote {target.name}: {len(signed)} bytes")
