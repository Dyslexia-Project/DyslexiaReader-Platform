import { useEffect, useRef, useState, type MouseEvent } from 'react';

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

export function ImageCropRotateEditor({
  file,
  onProcessedFileChange,
}: ImageCropRotateEditorProps) {
  const canvasRef = useRef<HTMLCanvasElement | null>(null);
  const imgRef = useRef<HTMLImageElement | null>(null);

  const [rotation, setRotation] = useState<number>(0); // 0, 90, 180, 270
  const [cropRect, setCropRect] = useState<CropRect | null>(null);
  const [dragStart, setDragStart] = useState<{ x: number; y: number } | null>(null);
  const [imageLoaded, setImageLoaded] = useState<boolean>(false);

  // Cargar imagen cuando cambia el archivo
  useEffect(() => {
    setRotation(0);
    setCropRect(null);
    setImageLoaded(false);

    const url = URL.createObjectURL(file);
    const img = new Image();
    img.onload = () => {
      imgRef.current = img;
      setImageLoaded(true);
    };
    img.src = url;

    return () => {
      URL.revokeObjectURL(url);
    };
  }, [file]);

  // Dibujar imagen rotada y recuadro de selección en el canvas
  useEffect(() => {
    const canvas = canvasRef.current;
    const img = imgRef.current;
    if (!canvas || !img || !imageLoaded) return;

    const ctx = canvas.getContext('2d');
    if (!ctx) return;

    const isVertical = rotation === 90 || rotation === 270;
    const rawW = isVertical ? img.height : img.width;
    const rawH = isVertical ? img.width : img.height;

    // Escalar para vista previa cómoda (máx 640px de ancho)
    const maxPreviewWidth = 640;
    const scale = rawW > maxPreviewWidth ? maxPreviewWidth / rawW : 1;
    const displayW = Math.round(rawW * scale);
    const displayH = Math.round(rawH * scale);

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

    // Dibujar máscara y borde si el usuario seleccionó un recorte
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

      ctx.strokeStyle = '#2563EB';
      ctx.lineWidth = 2;
      ctx.setLineDash([6, 4]);
      ctx.strokeRect(cropRect.x, cropRect.y, cropRect.width, cropRect.height);
      ctx.setLineDash([]);
    }
  }, [rotation, cropRect, imageLoaded]);

  // Exportar Blob recortado/rotado cada vez que termina una edición
  useEffect(() => {
    const img = imgRef.current;
    const previewCanvas = canvasRef.current;
    if (!img || !previewCanvas || !imageLoaded || dragStart) return;

    const offscreen = document.createElement('canvas');
    const isVertical = rotation === 90 || rotation === 270;
    const fullW = isVertical ? img.height : img.width;
    const fullH = isVertical ? img.width : img.height;

    // Primero renderizamos la imagen completa rotada
    const rotatedCanvas = document.createElement('canvas');
    rotatedCanvas.width = fullW;
    rotatedCanvas.height = fullH;
    const rCtx = rotatedCanvas.getContext('2d');
    if (!rCtx) return;

    rCtx.translate(fullW / 2, fullH / 2);
    rCtx.rotate((rotation * Math.PI) / 180);
    rCtx.drawImage(img, -img.width / 2, -img.height / 2);

    // Aplicamos recorte proporcional si existe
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
      if (!blob) return;
      const baseName = file.name.replace(/\.[^/.]+$/, '');
      const editedFile = new File([blob], `${baseName}-edited.png`, { type: 'image/png' });
      onProcessedFileChange(editedFile);
    }, 'image/png');
  }, [rotation, cropRect, imageLoaded, dragStart, file, onProcessedFileChange]);

  const getCanvasCoords = (e: MouseEvent<HTMLCanvasElement>) => {
    const canvas = canvasRef.current;
    if (!canvas) return { x: 0, y: 0 };
    const rect = canvas.getBoundingClientRect();
    const scaleX = canvas.width / rect.width;
    const scaleY = canvas.height / rect.height;
    return {
      x: Math.max(0, Math.min(canvas.width, (e.clientX - rect.left) * scaleX)),
      y: Math.max(0, Math.min(canvas.height, (e.clientY - rect.top) * scaleY)),
    };
  };

  const handleMouseDown = (e: MouseEvent<HTMLCanvasElement>) => {
    const coords = getCanvasCoords(e);
    setDragStart(coords);
    setCropRect({ x: coords.x, y: coords.y, width: 0, height: 0 });
  };

  const handleMouseMove = (e: MouseEvent<HTMLCanvasElement>) => {
    if (!dragStart) return;
    const current = getCanvasCoords(e);
    setCropRect({
      x: Math.min(dragStart.x, current.x),
      y: Math.min(dragStart.y, current.y),
      width: Math.abs(current.x - dragStart.x),
      height: Math.abs(current.y - dragStart.y),
    });
  };

  const handleMouseUp = () => {
    setDragStart(null);
  };

  const rotateLeft = () => {
    setCropRect(null);
    setRotation((prev) => (prev + 270) % 360);
  };

  const rotateRight = () => {
    setCropRect(null);
    setRotation((prev) => (prev + 90) % 360);
  };

  return (
    <div
      style={{
        marginTop: '16px',
        padding: '16px',
        borderRadius: '8px',
        border: '1px solid #CBD5E1',
        backgroundColor: '#F8FAFC',
      }}
    >
      <div
        style={{
          display: 'flex',
          justifyContent: 'space-between',
          alignItems: 'center',
          flexWrap: 'wrap',
          gap: '8px',
          marginBottom: '10px',
        }}
      >
        <div>
          <strong style={{ fontSize: '14px', color: '#0F172A' }}>
            Image Crop & Rotate Preview
          </strong>
          <div style={{ fontSize: '12px', color: '#475569' }}>
            Drag on the image to crop handwritten lines or rotate orientation ({rotation}°).
          </div>
        </div>

        <div style={{ display: 'flex', gap: '8px' }}>
          <button
            type="button"
            onClick={rotateLeft}
            style={{
              padding: '6px 10px',
              borderRadius: '6px',
              border: '1px solid #94A3B8',
              backgroundColor: '#FFFFFF',
              cursor: 'pointer',
              fontSize: '13px',
            }}
          >
            ↺ Rotate -90°
          </button>
          <button
            type="button"
            onClick={rotateRight}
            style={{
              padding: '6px 10px',
              borderRadius: '6px',
              border: '1px solid #94A3B8',
              backgroundColor: '#FFFFFF',
              cursor: 'pointer',
              fontSize: '13px',
            }}
          >
            ↻ Rotate +90°
          </button>
          {cropRect && cropRect.width > 8 && (
            <button
              type="button"
              onClick={() => setCropRect(null)}
              style={{
                padding: '6px 10px',
                borderRadius: '6px',
                border: '1px solid #F59E0B',
                backgroundColor: '#FFFBEB',
                color: '#92400E',
                cursor: 'pointer',
                fontSize: '13px',
              }}
            >
              Reset Crop
            </button>
          )}
        </div>
      </div>

      <div style={{ textAlign: 'center', overflowX: 'auto' }}>
        <canvas
          ref={canvasRef}
          onMouseDown={handleMouseDown}
          onMouseMove={handleMouseMove}
          onMouseUp={handleMouseUp}
          onMouseLeave={handleMouseUp}
          style={{
            maxWidth: '100%',
            borderRadius: '6px',
            border: '1px solid #94A3B8',
            cursor: 'crosshair',
            backgroundColor: '#E2E8F0',
          }}
        />
      </div>
    </div>
  );
}