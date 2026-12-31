package com.example.dyslexiaapp.document;

import org.junit.jupiter.api.Test;
import org.springframework.web.server.ResponseStatusException;

import javax.imageio.ImageIO;
import java.awt.Color;
import java.awt.Graphics2D;
import java.awt.image.BufferedImage;
import java.io.ByteArrayOutputStream;
import java.util.List;
import java.util.Optional;
import java.util.concurrent.atomic.AtomicReference;

import static org.assertj.core.api.Assertions.assertThat;
import static org.assertj.core.api.Assertions.assertThatThrownBy;

class ImageOrientationAndWebpTest {

    /**
     * (a) A JPEG carrying EXIF Orientation 6 (90 degrees clockwise) must be rotated before
     * transcoding, so the PNG forwarded to the ML service has width/height swapped relative to
     * the stored (sideways) JPEG raster.
     */
    @Test
    void jpegExifOrientation6IsAppliedBeforeTranscoding() throws Exception {
        // Stored raster is 40 wide x 20 tall; orientation 6 means it should display as 20 x 40.
        byte[] baseJpeg = jpeg(40, 20);
        byte[] jpegWithExif = injectExifOrientation(baseJpeg, 6, true);

        AtomicReference<byte[]> captured = new AtomicReference<>();
        AtomicReference<String> capturedMedia = new AtomicReference<>();
        HandwritingOcrClient capturingClient = new HandwritingOcrClient() {
            @Override public boolean isAvailable() { return true; }
            @Override public Optional<OcrResult> recognizePng(byte[] p, String m, String l, String s) {
                return Optional.empty();
            }
            @Override public Optional<OcrResult> recognizeImage(byte[] bytes, String model, String language,
                    String sourceType, String mediaType, String filename) {
                captured.set(bytes);
                capturedMedia.set(mediaType);
                return Optional.of(new OcrResult("x", "x", 0.9, "trocr-onnx", List.of()));
            }
        };
        DocumentExtractionService service = new DocumentExtractionService(capturingClient, 80, 200f);

        service.extract(jpegWithExif, DocumentExtractionResponse.Format.IMAGE,
                "en-US", "trocr", "HANDWRITTEN_IMAGE");

        BufferedImage sent = ImageIO.read(new java.io.ByteArrayInputStream(captured.get()));
        assertThat(sent.getWidth()).isEqualTo(20);
        assertThat(sent.getHeight()).isEqualTo(40);
        assertThat(capturedMedia.get()).isEqualTo("image/png");
    }

    @Test
    void exifOrientationReaderHandlesBothByteOrdersAndDefaultsSafely() throws Exception {
        byte[] jpeg = jpeg(10, 10);
        assertThat(DocumentExtractionService.exifOrientation(injectExifOrientation(jpeg, 6, true))).isEqualTo(6);
        assertThat(DocumentExtractionService.exifOrientation(injectExifOrientation(jpeg, 8, false))).isEqualTo(8);
        // Non-JPEG and malformed inputs default to 1 (no rotation).
        assertThat(DocumentExtractionService.exifOrientation(new byte[] {0, 1, 2, 3})).isEqualTo(1);
        assertThat(DocumentExtractionService.exifOrientation(jpeg)).isEqualTo(1);
    }

    @Test
    void applyExifOrientation6SwapsDimensions() {
        BufferedImage src = new BufferedImage(40, 20, BufferedImage.TYPE_INT_RGB);
        BufferedImage out = DocumentExtractionService.applyExifOrientation(src, 6);
        assertThat(out.getWidth()).isEqualTo(20);
        assertThat(out.getHeight()).isEqualTo(40);
    }

    /** (b) A WebP whose header declares more than 25 MP must be rejected. */
    @Test
    void webpExceedingPixelCapIsRejected() {
        // VP8X extended header advertising 6000 x 5000 = 30 MP > 25 MP cap.
        byte[] huge = vp8xWebp(6000, 5000);
        DocumentExtractionService service = new DocumentExtractionService(
                new UnavailableHandwritingOcrClient(), 80, 200f);
        assertThatThrownBy(() -> service.extract(huge, DocumentExtractionResponse.Format.IMAGE,
                "en-US", "trocr", "HANDWRITTEN_IMAGE"))
                .isInstanceOf(ResponseStatusException.class)
                .hasMessageContaining("safe dimensions limit");
    }

    /** (c) A within-bounds WebP must be forwarded with image/webp MIME type and .webp filename. */
    @Test
    void webpSentWithWebpMediaTypeAndFilename() {
        byte[] small = vp8xWebp(1000, 800); // 0.8 MP, within cap
        AtomicReference<String> media = new AtomicReference<>();
        AtomicReference<String> name = new AtomicReference<>();
        AtomicReference<byte[]> body = new AtomicReference<>();
        HandwritingOcrClient capturingClient = new HandwritingOcrClient() {
            @Override public boolean isAvailable() { return true; }
            @Override public Optional<OcrResult> recognizePng(byte[] p, String m, String l, String s) {
                return Optional.empty();
            }
            @Override public Optional<OcrResult> recognizeImage(byte[] bytes, String model, String language,
                    String sourceType, String mediaType, String filename) {
                media.set(mediaType);
                name.set(filename);
                body.set(bytes);
                return Optional.of(new OcrResult("x", "x", 0.9, "ppocrv6-onnx", List.of()));
            }
        };
        DocumentExtractionService service = new DocumentExtractionService(capturingClient, 80, 200f);

        service.extract(small, DocumentExtractionResponse.Format.IMAGE,
                "en-US", "ppocrv6", "PRINTED_IMAGE");

        assertThat(media.get()).isEqualTo("image/webp");
        assertThat(name.get()).isEqualTo("scanned-page.webp");
        // WebP bytes are forwarded verbatim (not transcoded).
        assertThat(body.get()).isEqualTo(small);
    }

    @Test
    void lossyVp8AndLosslessVp8lWebpDimensionsAreAcceptedAndBounded() {
        byte[] lossyOk = vp8LossyWebp(1200, 900);
        byte[] lossyHuge = vp8LossyWebp(6000, 5000);
        byte[] losslessOk = vp8lLosslessWebp(800, 600);
        byte[] losslessHuge = vp8lLosslessWebp(6000, 5000);

        AtomicReference<String> media = new AtomicReference<>();
        HandwritingOcrClient okClient = new HandwritingOcrClient() {
            @Override public boolean isAvailable() { return true; }
            @Override public Optional<OcrResult> recognizePng(byte[] p, String m, String l, String s) {
                return Optional.empty();
            }
            @Override public Optional<OcrResult> recognizeImage(byte[] bytes, String model, String language,
                    String sourceType, String mediaType, String filename) {
                media.set(mediaType);
                return Optional.of(new OcrResult("ok", "ok", 0.95, "ppocrv6-onnx", List.of()));
            }
        };
        DocumentExtractionService service = new DocumentExtractionService(okClient, 80, 200f);

        service.extract(lossyOk, DocumentExtractionResponse.Format.IMAGE, "en-US", "ppocrv6", "HANDWRITTEN_IMAGE");
        assertThat(media.get()).isEqualTo("image/webp");
        service.extract(losslessOk, DocumentExtractionResponse.Format.IMAGE, "en-US", "ppocrv6", "HANDWRITTEN_IMAGE");
        assertThat(media.get()).isEqualTo("image/webp");

        assertThatThrownBy(() -> service.extract(lossyHuge, DocumentExtractionResponse.Format.IMAGE,
                "en-US", "ppocrv6", "HANDWRITTEN_IMAGE"))
                .isInstanceOf(ResponseStatusException.class)
                .hasMessageContaining("safe dimensions limit");
        assertThatThrownBy(() -> service.extract(losslessHuge, DocumentExtractionResponse.Format.IMAGE,
                "en-US", "ppocrv6", "HANDWRITTEN_IMAGE"))
                .isInstanceOf(ResponseStatusException.class)
                .hasMessageContaining("safe dimensions limit");
    }

    private static byte[] vp8LossyWebp(int width, int height) {
        byte[] b = new byte[30];
        System.arraycopy("RIFF".getBytes(), 0, b, 0, 4);
        System.arraycopy("WEBP".getBytes(), 0, b, 8, 4);
        System.arraycopy("VP8 ".getBytes(), 0, b, 12, 4);
        // 3-byte uncompressed frame tag at 20..22 (bit 0 == 0 => keyframe)
        b[20] = (byte) 0x90;
        b[21] = (byte) 0x10;
        b[22] = 0x00;
        // Start code 0x9d 0x01 0x2a at 23..25
        b[23] = (byte) 0x9d;
        b[24] = 0x01;
        b[25] = 0x2a;
        b[26] = (byte) (width & 0xFF);
        b[27] = (byte) ((width >> 8) & 0x3F);
        b[28] = (byte) (height & 0xFF);
        b[29] = (byte) ((height >> 8) & 0x3F);
        return b;
    }

    private static byte[] vp8lLosslessWebp(int width, int height) {
        byte[] b = new byte[25];
        System.arraycopy("RIFF".getBytes(), 0, b, 0, 4);
        System.arraycopy("WEBP".getBytes(), 0, b, 8, 4);
        System.arraycopy("VP8L".getBytes(), 0, b, 12, 4);
        b[20] = 0x2f;
        int packed = ((width - 1) & 0x3FFF) | (((height - 1) & 0x3FFF) << 14);
        b[21] = (byte) (packed & 0xFF);
        b[22] = (byte) ((packed >> 8) & 0xFF);
        b[23] = (byte) ((packed >> 16) & 0xFF);
        b[24] = (byte) ((packed >> 24) & 0xFF);
        return b;
    }

    @Test
    void malformedWebpHeaderIsRejected() {
        byte[] bad = new byte[20];
        System.arraycopy("RIFF".getBytes(), 0, bad, 0, 4);
        System.arraycopy("WEBP".getBytes(), 0, bad, 8, 4);
        System.arraycopy("JUNK".getBytes(), 0, bad, 12, 4);
        DocumentExtractionService service = new DocumentExtractionService(
                new UnavailableHandwritingOcrClient(), 80, 200f);
        assertThatThrownBy(() -> service.extract(bad, DocumentExtractionResponse.Format.IMAGE,
                "en-US", "trocr", "HANDWRITTEN_IMAGE"))
                .isInstanceOf(ResponseStatusException.class);
    }

    // ----- helpers -----

    private static byte[] jpeg(int width, int height) throws Exception {
        BufferedImage img = new BufferedImage(width, height, BufferedImage.TYPE_INT_RGB);
        Graphics2D g = img.createGraphics();
        g.setColor(Color.WHITE);
        g.fillRect(0, 0, width, height);
        g.setColor(Color.BLACK);
        g.fillRect(0, 0, Math.max(1, width / 2), Math.max(1, height / 4));
        g.dispose();
        ByteArrayOutputStream out = new ByteArrayOutputStream();
        ImageIO.write(img, "jpg", out);
        return out.toByteArray();
    }

    /**
     * Inserts a minimal EXIF APP1 segment (TIFF IFD0 with a single Orientation tag) right after
     * the JPEG SOI marker. {@code bigEndian} selects MM vs II TIFF byte order.
     */
    private static byte[] injectExifOrientation(byte[] jpeg, int orientation, boolean bigEndian) {
        // TIFF header (8) + entry count (2) + 1 entry (12) + next-IFD offset (4) = 26 bytes.
        byte[] tiff = new byte[26];
        int p = 0;
        if (bigEndian) {
            tiff[p++] = 'M'; tiff[p++] = 'M';
            tiff[p++] = 0x00; tiff[p++] = 0x2A;
            putUInt(tiff, p, 8, 4, true); p += 4; // IFD0 offset = 8
            putUInt(tiff, p, 1, 2, true); p += 2; // entry count
            putUInt(tiff, p, 0x0112, 2, true); p += 2; // tag
            putUInt(tiff, p, 3, 2, true); p += 2; // type SHORT
            putUInt(tiff, p, 1, 4, true); p += 4; // count
            putUInt(tiff, p, orientation, 2, true); p += 2; // value (left-aligned)
            putUInt(tiff, p, 0, 2, true); p += 2; // value padding
            putUInt(tiff, p, 0, 4, true); // next IFD offset
        } else {
            tiff[p++] = 'I'; tiff[p++] = 'I';
            tiff[p++] = 0x2A; tiff[p++] = 0x00;
            putUInt(tiff, p, 8, 4, false); p += 4;
            putUInt(tiff, p, 1, 2, false); p += 2;
            putUInt(tiff, p, 0x0112, 2, false); p += 2;
            putUInt(tiff, p, 3, 2, false); p += 2;
            putUInt(tiff, p, 1, 4, false); p += 4;
            putUInt(tiff, p, orientation, 2, false); p += 2;
            putUInt(tiff, p, 0, 2, false); p += 2;
            putUInt(tiff, p, 0, 4, false);
        }

        byte[] exifPrefix = {'E', 'x', 'i', 'f', 0, 0};
        int app1DataLen = 2 + exifPrefix.length + tiff.length; // length field counts itself
        byte[] app1 = new byte[2 + 2 + exifPrefix.length + tiff.length];
        int q = 0;
        app1[q++] = (byte) 0xFF; app1[q++] = (byte) 0xE1;
        app1[q++] = (byte) ((app1DataLen >> 8) & 0xFF);
        app1[q++] = (byte) (app1DataLen & 0xFF);
        System.arraycopy(exifPrefix, 0, app1, q, exifPrefix.length); q += exifPrefix.length;
        System.arraycopy(tiff, 0, app1, q, tiff.length);

        // Insert after SOI (bytes 0-1 = FF D8).
        byte[] out = new byte[jpeg.length + app1.length];
        out[0] = jpeg[0];
        out[1] = jpeg[1];
        System.arraycopy(app1, 0, out, 2, app1.length);
        System.arraycopy(jpeg, 2, out, 2 + app1.length, jpeg.length - 2);
        return out;
    }

    private static void putUInt(byte[] b, int offset, int value, int length, boolean bigEndian) {
        for (int i = 0; i < length; i++) {
            int shift = bigEndian ? (length - 1 - i) : i;
            b[offset + i] = (byte) ((value >> (8 * shift)) & 0xFF);
        }
    }

    /** Builds a minimal RIFF/WebP file with a VP8X extended chunk declaring the given canvas size. */
    private static byte[] vp8xWebp(int width, int height) {
        byte[] b = new byte[30];
        System.arraycopy("RIFF".getBytes(), 0, b, 0, 4);
        // RIFF size = file size - 8
        putUInt(b, 4, b.length - 8, 4, false);
        System.arraycopy("WEBP".getBytes(), 0, b, 8, 4);
        System.arraycopy("VP8X".getBytes(), 0, b, 12, 4);
        putUInt(b, 16, 10, 4, false); // VP8X chunk payload size
        b[20] = 0x00; // flags
        b[21] = 0x00; b[22] = 0x00; b[23] = 0x00; // reserved
        int wMinus1 = width - 1;
        int hMinus1 = height - 1;
        b[24] = (byte) (wMinus1 & 0xFF);
        b[25] = (byte) ((wMinus1 >> 8) & 0xFF);
        b[26] = (byte) ((wMinus1 >> 16) & 0xFF);
        b[27] = (byte) (hMinus1 & 0xFF);
        b[28] = (byte) ((hMinus1 >> 8) & 0xFF);
        b[29] = (byte) ((hMinus1 >> 16) & 0xFF);
        return b;
    }
}
