import type { ReactNode } from 'react';
import { StyleSheet, View } from 'react-native';
import { Reveal } from './motion';
import { Text } from './Typography';
import { styles as s } from './theme';

export function PageHeading({ title, subtitle, compact, children }: {
  title: string; subtitle: string; compact: boolean; children?: ReactNode;
}) {
  return (
    <Reveal style={styles.row}>
      <View style={styles.copy}>
        <Text accessibilityRole="header" style={[s.h1, compact && s.h1Compact]}>{title}</Text>
        <Text style={s.subtitle}>{subtitle}</Text>
      </View>
      {children}
    </Reveal>
  );
}

const styles = StyleSheet.create({
  row: { flexDirection: 'row', alignItems: 'center', gap: 10 },
  copy: { flex: 1, minWidth: 0 },
});
