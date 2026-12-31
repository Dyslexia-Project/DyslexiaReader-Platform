import { createContext, useCallback, useContext, useMemo, useState, type ReactNode } from 'react';
import type { ColorTheme, ReadingProfile, ThemePalette } from '../types/profile';
import {
  COLOR_THEME_PALETTES,
  getFontFamilyCSS,
  loadActiveProfile,
  saveActiveProfile,
} from '../types/profile';

interface ProfileContextType {
  /** The user's active reading profile, shared across the whole web app. */
  profile: ReadingProfile;
  /** Replace the active profile and persist it so every screen stays in sync. */
  setProfile: (next: ReadingProfile) => void;
  /** Color tokens for the active theme (never pure #FFFFFF glare). */
  theme: ThemePalette;
  /** CSS font stack for the active reading font. */
  fontFamilyCSS: string;
}

const ProfileContext = createContext<ProfileContextType | undefined>(undefined);

export function ProfileProvider({ children }: { children: ReactNode }) {
  const [profile, setProfileState] = useState<ReadingProfile>(loadActiveProfile);

  const setProfile = useCallback((next: ReadingProfile) => {
    setProfileState(next);
    saveActiveProfile(next);
  }, []);

  const value = useMemo<ProfileContextType>(() => {
    const themeKey: ColorTheme = profile.theme;
    return {
      profile,
      setProfile,
      theme: COLOR_THEME_PALETTES[themeKey],
      fontFamilyCSS: getFontFamilyCSS(profile.fontFamily),
    };
  }, [profile, setProfile]);

  return <ProfileContext.Provider value={value}>{children}</ProfileContext.Provider>;
}

// eslint-disable-next-line react-refresh/only-export-components
export function useProfile(): ProfileContextType {
  const context = useContext(ProfileContext);
  if (!context) {
    throw new Error('useProfile must be used within a ProfileProvider');
  }
  return context;
}
