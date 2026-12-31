import { useEffect, useRef, useState, type PointerEvent } from 'react';
import { useProfile } from '../context/ProfileContext';

interface ImageCropRotateEditorProps {
  file: File;
  onProcessedFileChange: (processedFile: File) => void;
}

interface CropRect {
  x: number;
  y: number;
  width: number;
  height: number;
}

interface PercentCrop {
  left: number;
  top: number;
  width: number;
  height: number;
}

export function ImageCropRotateEditor({
  file,
  onProcessedFileChange,
}: ImageCropRotateEditorProps) {
  const { theme } = useProfile();
  const canvasRef = useRef<HTMLCanvasElement | null>(null);
  const imgRef = useRef<HTMLImageElement | null>(null);

  const [rotation, setRotation] = useState<number>(0); // 0, 90, 180, 270
  const [cropRect, setCropRect] = useState<CropRect | null>(null);
  const [dragStart, setDragStart] = useState<{ x: number; y: number } | null>(null);
  const [imageLoaded, setImageLoaded] = useState<boolean>(false);
  const [previewFailed, setPreviewFailed] = useState<boolean>(false);
  const [showNumericCrop, setShowNumericCrop] = useState<boolean>(false);
  const [numericCrop, setNumericCrop] = useState<PercentCrop>({
    left: 10,
    top: 10,
    width: 80,
    height: 80,
  });

  // Load selected image in session memory
  useEffect(() => {
    let active = true;
    const url = URL.createObjectURL(file);
    const img = new Image();
    img.onload = () => {
      if (!active) return;
      imgRef.current = img;
      setPreviewFailed(false);
      setImageLoaded(true);
    };
    img.onerror = () => {
      if (!active) return;
      imgRef.current = null;
      setImageLoaded(false);
      setPreviewFailed(true);
      onProcessedFileChange(file);
    };
    img.src = url;

    return () => {
      active = false;
      URL.revokeObjectURL(url);
    };
  }, [file, onProcessedFileChange]);

  const hasActiveCrop = Boolean(cropRect && cropRect.width > 8 && cropRect.height > 8);
  const hasEdits = rotation !== 0 || hasActiveCrop;

  // Render rotated image and optional crop overlay on the preview canvas
  useEffect(() => {
    const canvas = canvasRef.current;
    const img = imgRef.current;
    if (!canvas || !img || !imageLoaded) return;

    const ctx = canvas.getContext('2d');
    if (!ctx) return;

    const isVertical = rotation === 90 || rotation === 270;
    const rawW = isVertical ? img.height : img.width;
    const rawH = isVertical ? img.width : img.height;

    const maxPreviewWidth = 640;
    const scale = rawW > maxPreviewWidth ? maxPreviewWidth / rawW : 1;
    const displayW = Math.max(1, Math.round(rawW * scale));
    const displayH = Math.max(1, Math.round(rawH * scale));

    canvas.width = displayW;
    canvas.height = displayH;

    ctx.clearRect(0, 0, displayW, displayH);
    ctx.save();
    ctx.translate(displayW / 2, displayH / 2);
    ctx.rotate((rotation * Math.PI) / 180);
    ctx.drawImage(
      img,
      (-img.width * scale) / 2,
      (-img.height * scale) / 2,
      img.width * scale,
      img.height * scale,
    );
    ctx.restore();

    if (cropRect && cropRect.width > 8 && cropRect.height > 8) {
      ctx.fillStyle = 'rgba(15, 23, 42, 0.45)';
      ctx.fillRect(0, 0, displayW, cropRect.y);
      ctx.fillRect(
        0,
        cropRect.y + cropRect.height,
        displayW,
        displayH - (cropRect.y + cropRect.height),
      );
      ctx.fillRect(0, cropRect.y, cropRect.x, cropRect.height);
      ctx.fillRect(
        cropRect.x + cropRect.width,
        cropRect.y,
        displayW - (cropRect.x + cropRect.width),
        cropRect.height,
      );

      ctx.strokeStyle = '#155EEF';
      ctx.lineWidth = 2;
      ctx.setLineDash([6, 4]);
      ctx.strokeRect(cropRect.x, cropRect.y, cropRect.width, cropRect.height);
      ctx.setLineDash([]);
    }
  }, [rotation, cropRect, imageLoaded]);

  // Export derived cropped/rotated image only when edits exist; otherwise retain original bytes
  useEffect(() => {
    const img = imgRef.current;
    const previewCanvas = canvasRef.current;
    if (!img || !previewCanvas || !imageLoaded || dragStart) return;

    if (!hasEdits) {
      onProcessedFileChange(file);
      return;
    }

    let cancelled = false;
    const offscreen = document.createElement('canvas');
    const isVertical = rotation === 90 || rotation === 270;
    const fullW = isVertical ? img.height : img.width;
    const fullH = isVertical ? img.width : img.height;

    const rotatedCanvas = document.createElement('canvas');
    rotatedCanvas.width = fullW;
    rotatedCanvas.height = fullH;
    const rCtx = rotatedCanvas.getContext('2d');
    if (!rCtx) return;

    rCtx.translate(fullW / 2, fullH / 2);
    rCtx.rotate((rotation * Math.PI) / 180);
    rCtx.drawImage(img, -img.width / 2, -img.height / 2);

    if (cropRect && cropRect.width > 8 && cropRect.height > 8 && previewCanvas.width > 0) {
      const ratioX = fullW / previewCanvas.width;
      const ratioY = fullH / previewCanvas.height;
      const sx = Math.max(0, Math.round(cropRect.x * ratioX));
      const sy = Math.max(0, Math.round(cropRect.y * ratioY));
      const sw = Math.min(fullW - sx, Math.round(cropRect.width * ratioX));
      const sh = Math.min(fullH - sy, Math.round(cropRect.height * ratioY));

      offscreen.width = Math.max(1, sw);
      offscreen.height = Math.max(1, sh);
      const oCtx = offscreen.getContext('2d');
      oCtx?.drawImage(rotatedCanvas, sx, sy, sw, sh, 0, 0, sw, sh);
    } else {
      offscreen.width = fullW;
      offscreen.height = fullH;
      const oCtx = offscreen.getContext('2d');
      oCtx?.drawImage(rotatedCanvas, 0, 0);
    }

    offscreen.toBlob((blob) => {
      if (cancelled || !blob) return;
      const baseName = file.name.replace(/\.[^/.]+$/, '');
      const editedFile = new File([blob], `${baseName}-edited.png`, { type: 'image/png' });
      onProcessedFileChange(editedFile);
    }, 'image/png');

    return () => {
      cancelled = true;
    };
  }, [rotation, cropRect, imageLoaded, dragStart, file, hasEdits, onProcessedFileChange]);

  const getCanvasCoords = (e: PointerEvent<HTMLCanvasElement>) => {
    const canvas = canvasRef.current;
    if (!canvas) return { x: 0, y: 0 };
    const rect = canvas.getBoundingClientRect();
    const scaleX = rect.width > 0 ? canvas.width / rect.width : 1;
    const scaleY = rect.height > 0 ? canvas.height / rect.height : 1;
    return {
      x: Math.max(0, Math.min(canvas.width, (e.clientX - rect.left) * scaleX)),
      y: Math.max(0, Math.min(canvas.height, (e.clientY - rect.top) * scaleY)),
    };
  };

  const handlePointerDown = (e: PointerEvent<HTMLCanvasElement>) => {
    e.currentTarget.setPointerCapture(e.pointerId);
    const coords = getCanvasCoords(e);
    setDragStart(coords);
    setCropRect({ x: coords.x, y: coords.y, width: 0, height: 0 });
  };

  const handlePointerMove = (e: PointerEvent<HTMLCanvasElement>) => {
    if (!dragStart) return;
    const current = getCanvasCoords(e);
    setCropRect({
      x: Math.min(dragStart.x, current.x),
      y: Math.min(dragStart.y, current.y),
      width: Math.abs(current.x - dragStart.x),
      height: Math.abs(current.y - dragStart.y),
    });
  };

  const handlePointerUp = (e: PointerEvent<HTMLCanvasElement>) => {
    if (!dragStart) return;
    if (e.currentTarget.hasPointerCapture(e.pointerId)) {
      e.currentTarget.releasePointerCapture(e.pointerId);
    }
    setDragStart(null);
    if (cropRect && (cropRect.width <= 8 || cropRect.height <= 8)) {
      setCropRect(null);
    }
  };

  const rotateLeft = () => {
    setCropRect(null);
    setRotation((prev) => (prev + 270) % 360);
  };

  const rotateRight = () => {
    setCropRect(null);
    setRotation((prev) => (prev + 90) % 360);
  };

  const resetImage = () => {
    setRotation(0);
    setCropRect(null);
    setNumericCrop({ left: 10, top: 10, width: 80, height: 80 });
  };

  const applyNumericCrop = () => {
    const canvas = canvasRef.current;
    if (!canvas || canvas.width <= 0 || canvas.height <= 0) return;

    const clampedLeft = Math.max(0, Math.min(90, numericCrop.left));
    const clampedTop = Math.max(0, Math.min(90, numericCrop.top));
    const clampedWidth = Math.max(10, Math.min(100 - clampedLeft, numericCrop.width));
    const clampedHeight = Math.max(10, Math.min(100 - clampedTop, numericCrop.height));

    setNumericCrop({
      left: clampedLeft,
      top: clampedTop,
      width: clampedWidth,
      height: clampedHeight,
    });

    setCropRect({
      x: Math.round((clampedLeft / 100) * canvas.width),
      y: Math.round((clampedTop / 100) * canvas.height),
      width: Math.max(10, Math.round((clampedWidth / 100) * canvas.width)),
      height: Math.max(10, Math.round((clampedHeight / 100) * canvas.height)),
    });
  };

  const buttonStyle = {
    padding: '7px 12px',
    borderRadius: '6px',
    border: `1px solid ${theme.border}`,
    backgroundColor: theme.surfaceElevated,
    color: theme.text,
    cursor: 'pointer',
    fontSize: '13px',
    fontWeight: 600,
  } as const;

  return (
    <section
      aria-label="Image crop and rotate editor"
      style={{
        marginTop: '16px',
        padding: '16px',
        borderRadius: '10px',
        border: `1px solid ${theme.border}`,
        backgroundColor: theme.surface,
        color: theme.text,
      }}
    >
      <div
        style={{
          display: 'flex',
          justifyContent: 'space-between',
          alignItems: 'center',
          flexWrap: 'wrap',
          gap: '10px',
          marginBottom: '12px',
        }}
      >
        <div>
          <strong style={{ fontSize: '15px', color: theme.text }}>
            Image Crop &amp; Rotate Preview
          </strong>
          <div style={{ fontSize: '13px', color: theme.mutedText, marginTop: '2px' }}>
            Drag on the image or use numeric crop controls. Orientation: <strong>{rotation}°</strong>
            {hasActiveCrop ? ' • Custom crop applied' : ' • Full image'}
          </div>
        </div>

        <div style={{ display: 'flex', gap: '8px', flexWrap: 'wrap' }}>
          <button type="button" onClick={rotateLeft} style={buttonStyle} disabled={previewFailed}>
            ↺ Rotate Left (-90°)
          </button>
          <button type="button" onClick={rotateRight} style={buttonStyle} disabled={previewFailed}>
            ↻ Rotate Right (+90°)
          </button>
          <button
            type="button"
            onClick={() => setShowNumericCrop((prev) => !prev)}
            aria-expanded={showNumericCrop}
            style={{
              ...buttonStyle,
              borderColor: showNumericCrop ? theme.focus : theme.border,
              backgroundColor: showNumericCrop ? theme.focus : theme.surfaceElevated,
              color: showNumericCrop ? theme.onFocus : theme.text,
            }}
            disabled={previewFailed}
          >
            Crop Controls
          </button>
          {hasEdits && (
            <button
              type="button"
              onClick={resetImage}
              style={{
                padding: '7px 12px',
                borderRadius: '6px',
                border: `1px solid ${theme.focus}`,
                backgroundColor: theme.surfaceElevated,
                color: theme.text,
                cursor: 'pointer',
                fontSize: '13px',
                fontWeight: 600,
              }}
            >
              Reset Image
            </button>
          )}
        </div>
      </div>

      {showNumericCrop && !previewFailed && (
        <div
          style={{
            marginBottom: '12px',
            padding: '12px',
            borderRadius: '8px',
            backgroundColor: theme.background,
            border: `1px solid ${theme.borderSubtle}`,
            display: 'flex',
            flexWrap: 'wrap',
            gap: '12px',
            alignItems: 'flex-end',
          }}
        >
          {(
            [
              { key: 'left', label: 'Left (%)' },
              { key: 'top', label: 'Top (%)' },
              { key: 'width', label: 'Width (%)' },
              { key: 'height', label: 'Height (%)' },
            ] as const
          ).map(({ key, label }) => (
            <label
              key={key}
              style={{ display: 'flex', flexDirection: 'column', gap: '4px', fontSize: '12px', fontWeight: 600, color: theme.text }}
            >
              {label}
              <input
                type="number"
                min={key === 'width' || key === 'height' ? 10 : 0}
                max={key === 'width' || key === 'height' ? 100 : 90}
                step={5}
                value={numericCrop[key]}
                onChange={(e) =>
                  setNumericCrop((prev) => ({
                    ...prev,
                    [key]: Number.isFinite(Number(e.target.value)) ? Number(e.target.value) : prev[key],
                  }))
                }
                style={{
                  width: '84px',
                  padding: '6px 8px',
                  borderRadius: '6px',
                  border: `1px solid ${theme.border}`,
                  backgroundColor: theme.surfaceElevated,
                  color: theme.text,
                }}
              />
            </label>
          ))}

          <button
            type="button"
            onClick={applyNumericCrop}
            style={{
              padding: '7px 14px',
              borderRadius: '6px',
              border: 'none',
              backgroundColor: theme.focus,
              color: theme.onFocus,
              fontSize: '13px',
              fontWeight: 600,
              cursor: 'pointer',
            }}
          >
            Apply Crop
          </button>
          {hasActiveCrop && (
            <button type="button" onClick={() => setCropRect(null)} style={buttonStyle}>
              Clear Crop
            </button>
          )}
        </div>
      )}

      {previewFailed ? (
        <div
          role="status"
          style={{
            padding: '16px',
            borderRadius: '8px',
            backgroundColor: theme.background,
            border: `1px solid ${theme.borderSubtle}`,
            color: theme.text,
            fontSize: '14px',
          }}
        >
          Preview unavailable; you can still process this supported file.
        </div>
      ) : (
        <div style={{ textAlign: 'center', overflowX: 'auto' }}>
          <canvas
            ref={canvasRef}
            onPointerDown={handlePointerDown}
            onPointerMove={handlePointerMove}
            onPointerUp={handlePointerUp}
            onPointerCancel={handlePointerUp}
            aria-label={`Image preview for ${file.name}, rotated ${rotation} degrees`}
            style={{
              maxWidth: '100%',
              borderRadius: '6px',
              border: `1px solid ${theme.border}`,
              cursor: 'crosshair',
              backgroundColor: theme.background,
              touchAction: 'none',
            }}
          />
        </div>
      )}
    </section>
  );
}
