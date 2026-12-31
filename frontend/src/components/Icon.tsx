import { useMemo, type CSSProperties } from 'react';
import readSvg from '../assets/icons/read.svg?raw';
import pauseSvg from '../assets/icons/pause.svg?raw';
import stopSvg from '../assets/icons/stop.svg?raw';
import comfortSvg from '../assets/icons/comfort.svg?raw';
import uploadSvg from '../assets/icons/upload.svg?raw';
import rulerSvg from '../assets/icons/ruler.svg?raw';
import highlightSvg from '../assets/icons/highlight.svg?raw';
import bionicSvg from '../assets/icons/bionic.svg?raw';
import themeSvg from '../assets/icons/theme.svg?raw';
import voiceSvg from '../assets/icons/voice.svg?raw';
import settingsSvg from '../assets/icons/settings.svg?raw';
import helpSvg from '../assets/icons/help.svg?raw';

/**
 * Accessible inline SVG icons that inherit `currentColor` so they follow the
 * active ReadingProfile theme ink. Each icon already carries aria-hidden="true"
 * and must sit beside a visible 1-2 word text label (WCAG COGA).
 */
export type IconName =
  | 'read'
  | 'pause'
  | 'stop'
  | 'comfort'
  | 'upload'
  | 'ruler'
  | 'highlight'
  | 'bionic'
  | 'theme'
  | 'voice'
  | 'settings'
  | 'help';

const RAW_ICONS: Record<IconName, string> = {
  read: readSvg,
  pause: pauseSvg,
  stop: stopSvg,
  comfort: comfortSvg,
  upload: uploadSvg,
  ruler: rulerSvg,
  highlight: highlightSvg,
  bionic: bionicSvg,
  theme: themeSvg,
  voice: voiceSvg,
  settings: settingsSvg,
  help: helpSvg,
};

interface IconProps {
  name: IconName;
  /** Rendered pixel size for width and height. Defaults to 20. */
  size?: number;
  style?: CSSProperties;
}

/** Replace the fixed width/height on the source SVG with the requested size. */
function sizedSvg(raw: string, size: number): string {
  return raw
    .replace(/\bwidth="\d+"/, `width="${size}"`)
    .replace(/\bheight="\d+"/, `height="${size}"`);
}

export function Icon({ name, size = 20, style }: IconProps) {
  const html = useMemo(() => sizedSvg(RAW_ICONS[name], size), [name, size]);
  return (
    <span
      aria-hidden="true"
      style={{ display: 'inline-flex', alignItems: 'center', flexShrink: 0, ...style }}
      dangerouslySetInnerHTML={{ __html: html }}
    />
  );
}
