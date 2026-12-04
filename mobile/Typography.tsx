import { Onest_400Regular } from '@expo-google-fonts/onest/400Regular';
import { Onest_600SemiBold } from '@expo-google-fonts/onest/600SemiBold';
import { Onest_700Bold } from '@expo-google-fonts/onest/700Bold';
import { Onest_800ExtraBold } from '@expo-google-fonts/onest/800ExtraBold';
import { useFonts } from 'expo-font';
import { createContext, useContext } from 'react';
import type { ReactNode } from 'react';
import { StyleSheet, Text as NativeText, TextInput as NativeInput } from 'react-native';
import type { TextInputProps, TextProps } from 'react-native';

const fonts = { Onest_400Regular, Onest_600SemiBold, Onest_700Bold, Onest_800ExtraBold };
const FontsReady = createContext(false);

export function Typography({ children }: { children: ReactNode }) {
  const [loaded] = useFonts(fonts);
  return <FontsReady.Provider value={loaded}>{children}</FontsReady.Provider>;
}

export function Text({ style, ...props }: TextProps) {
  const loaded = useContext(FontsReady);
  const weight = StyleSheet.flatten(style)?.fontWeight;
  const number = weight === 'bold' ? 700 : Number(weight);
  const family = number >= 800 ? 'Onest_800ExtraBold' : number >= 700 ? 'Onest_700Bold' :
    number >= 500 ? 'Onest_600SemiBold' : 'Onest_400Regular';
  return <NativeText {...props} style={[style, loaded && { fontFamily: family, fontWeight: 'normal' }]} />;
}

export function TextInput({ style, ...props }: TextInputProps) {
  const loaded = useContext(FontsReady);
  return <NativeInput {...props} style={[style, loaded && { fontFamily: 'Onest_400Regular' }]} />;
}
