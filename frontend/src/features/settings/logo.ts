import { useQuery } from '@tanstack/react-query';
import { api } from '../../lib/api';
import { useMe } from '../auth/useAuth';

/** Logos are shown at most 512 px wide; bigger photos are shrunk before upload. */
const MAX_SIDE = 512;
const MAX_BYTES = 1024 * 1024;

function toDataUrl(blob: Blob): Promise<string> {
  return new Promise((resolve, reject) => {
    const reader = new FileReader();
    reader.onload = () => {
      if (typeof reader.result === 'string') resolve(reader.result);
      else reject(new Error('unexpected result'));
    };
    reader.onerror = () => reject(reader.error ?? new Error('read failed'));
    reader.readAsDataURL(blob);
  });
}

/**
 * The school's logo as a data: URL, or null when none was uploaded. The request needs the
 * access token, so it is fetched (not a plain <img src>); the version in the key changes
 * with every upload, so a cached copy is never stale. Kept for offline use.
 */
export function useSchoolLogo(): string | null {
  const me = useMe();
  const version = me.school_logo ?? null;
  const logo = useQuery({
    queryKey: ['school-logo', version],
    queryFn: async ({ signal }) =>
      toDataUrl(await api.get<Blob>('/school/logo', { v: version }, signal)),
    enabled: version !== null,
    staleTime: Infinity,
    retry: false,
  });
  return version ? (logo.data ?? null) : null;
}

function loadImage(file: File): Promise<HTMLImageElement> {
  return new Promise((resolve, reject) => {
    const url = URL.createObjectURL(file);
    const img = new Image();
    img.onload = () => {
      URL.revokeObjectURL(url);
      resolve(img);
    };
    img.onerror = () => {
      URL.revokeObjectURL(url);
      reject(new Error('not an image'));
    };
    img.src = url;
  });
}

function canvasBlob(canvas: HTMLCanvasElement, type: string): Promise<Blob | null> {
  return new Promise((resolve) => canvas.toBlob(resolve, type, 0.9));
}

/**
 * Any photo the phone can show (JPG, PNG, WebP, …) -> PNG/JPEG of at most 512 px and 1 MB,
 * which is what the server accepts. Throws if the file isn't a readable image.
 */
export async function prepareLogo(file: File): Promise<Blob> {
  const img = await loadImage(file);
  const scale = Math.min(1, MAX_SIDE / Math.max(img.naturalWidth, img.naturalHeight));
  const canvas = document.createElement('canvas');
  canvas.width = Math.max(1, Math.round(img.naturalWidth * scale));
  canvas.height = Math.max(1, Math.round(img.naturalHeight * scale));
  const ctx = canvas.getContext('2d');
  if (!ctx) throw new Error('no canvas');
  const keepTransparency = file.type === 'image/png' || file.type === 'image/webp';
  if (!keepTransparency) {
    ctx.fillStyle = '#ffffff';
    ctx.fillRect(0, 0, canvas.width, canvas.height);
  }
  ctx.drawImage(img, 0, 0, canvas.width, canvas.height);
  let blob = await canvasBlob(canvas, keepTransparency ? 'image/png' : 'image/jpeg');
  if (blob && blob.size > MAX_BYTES) blob = await canvasBlob(canvas, 'image/jpeg');
  if (!blob) throw new Error('encode failed');
  return blob;
}
