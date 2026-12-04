import { useEffect, useMemo } from 'react';
import { Animated, Easing, Platform, StyleSheet, View } from 'react-native';
import { useReducedMotion } from './motion';

const COLORS = ['#FFD166', '#FF7B7B', '#4ECDC4', '#8B7CFF', '#FFFFFF', '#FF9F43', '#57C7FF'];

type Piece = {
  left: number;
  top: number;
  size: number;
  color: string;
  dx: number;
  dy: number;
  spin: number;
  delay: number;
  duration: number;
};

function buildPieces(count: number): Piece[] {
  return Array.from({ length: count }, (_, index) => {
    // Upward fan from the bottom middle so pieces reach the whole card.
    const angle = -Math.PI * (0.1 + Math.random() * 0.8);
    const distance = 90 + Math.random() * 150;
    return {
      left: 0.5 + (Math.random() - 0.5) * 0.06,
      top: 0.88 + Math.random() * 0.06,
      size: 5 + Math.random() * 6,
      color: COLORS[index % COLORS.length],
      dx: Math.cos(angle) * distance,
      dy: Math.sin(angle) * distance,
      spin: (Math.random() > 0.5 ? 1 : -1) * (180 + Math.random() * 360),
      delay: Math.random() * 1200,
      duration: 1600 + Math.random() * 900,
    };
  });
}

/** Decorative confetti burst that stays inside its absolutely-positioned layer. */
export function Confetti({ count = 32, radius = 22 }: { count?: number; radius?: number }) {
  const reduced = useReducedMotion();
  const pieces = useMemo(() => buildPieces(count), [count]);
  const values = useMemo(() => pieces.map(() => new Animated.Value(0)), [pieces]);

  useEffect(() => {
    if (reduced) return;
    const animations = pieces.map((piece, index) => Animated.loop(Animated.sequence([
      Animated.delay(piece.delay),
      Animated.timing(values[index], {
        toValue: 1, duration: piece.duration, easing: Easing.out(Easing.quad),
        useNativeDriver: Platform.OS !== 'web',
      }),
      Animated.timing(values[index], { toValue: 0, duration: 0, useNativeDriver: Platform.OS !== 'web' }),
    ])));
    animations.forEach(animation => animation.start());
    return () => animations.forEach(animation => animation.stop());
  }, [pieces, reduced, values]);

  if (reduced) return null;

  return (
    <View pointerEvents="none" accessibilityElementsHidden importantForAccessibility="no-hide-descendants"
      style={[styles.layer, { borderRadius: radius }]}>
      {pieces.map((piece, index) => {
        const value = values[index];
        const translateX = value.interpolate({ inputRange: [0, 1], outputRange: [0, piece.dx] });
        const fall = Math.abs(piece.dy) * 0.55 + 80;
        const translateY = value.interpolate({
          inputRange: [0, 0.45, 1], outputRange: [0, piece.dy, fall],
        });
        const opacity = value.interpolate({ inputRange: [0, 0.7, 1], outputRange: [1, 1, 0] });
        const rotate = value.interpolate({ inputRange: [0, 1], outputRange: ['0deg', `${piece.spin}deg`] });
        const scale = value.interpolate({ inputRange: [0, 0.12, 1], outputRange: [0.3, 1, 0.85] });
        return (
          <Animated.View key={index} style={[styles.piece, {
            left: `${piece.left * 100}%`, top: `${piece.top * 100}%`,
            width: piece.size, height: piece.size * 1.7,
            marginLeft: -piece.size / 2, marginTop: -piece.size,
            backgroundColor: piece.color, opacity,
            transform: [{ translateX }, { translateY }, { rotate }, { scale }],
          }]} />
        );
      })}
    </View>
  );
}

const styles = StyleSheet.create({
  layer: { position: 'absolute', top: 0, right: 0, bottom: 0, left: 0, overflow: 'hidden' },
  piece: { position: 'absolute', borderRadius: 2 },
});
