import { useEffect, useRef, useState } from 'react';
import type { ComponentProps, ReactNode } from 'react';
import { AccessibilityInfo, Animated, Easing, Platform, Pressable } from 'react-native';
import type { StyleProp, ViewStyle } from 'react-native';

export function useReducedMotion() {
  const [reduce, setReduce] = useState(() => Platform.OS === 'web' && typeof matchMedia === 'function'
    ? matchMedia('(prefers-reduced-motion: reduce)').matches : false);
  useEffect(() => {
    if (Platform.OS === 'web' && typeof matchMedia === 'function') {
      const query = matchMedia('(prefers-reduced-motion: reduce)');
      const listener = () => setReduce(query.matches);
      query.addEventListener?.('change', listener);
      return () => query.removeEventListener?.('change', listener);
    }
    let mounted = true;
    void AccessibilityInfo.isReduceMotionEnabled().then(value => { if (mounted) setReduce(value); }).catch(() => {});
    const subscription = AccessibilityInfo.addEventListener('reduceMotionChanged', setReduce);
    return () => { mounted = false; subscription.remove(); };
  }, []);
  return reduce;
}

const AnimatedPressable = Animated.createAnimatedComponent(Pressable);

// Huashu's short hover and press transitions, expressed with React Native Animated.
export function MotionPressable({ style, disabled, ...props }: Omit<ComponentProps<typeof Pressable>, 'style'> & { style?: StyleProp<ViewStyle> }) {
  const reduced = useReducedMotion();
  const scale = useRef(new Animated.Value(1)).current;
  const hovered = useRef(false);
  const [focused, setFocused] = useState(false);

  function animate(toValue: number) {
    if (reduced) return;
    Animated.timing(scale, {
      toValue, duration: 150, easing: Easing.out(Easing.cubic), useNativeDriver: Platform.OS !== 'web',
    }).start();
  }

  return <AnimatedPressable {...props} disabled={disabled}
    style={[style, !reduced && { transform: [{ scale }] }, Platform.OS === 'web' && focused && {
      outlineWidth: 2, outlineOffset: 2, outlineStyle: 'solid', outlineColor: '#2A65BD',
    }]}
    onFocus={event => {
      const target = event.currentTarget as unknown as { matches?: (selector: string) => boolean };
      setFocused(Platform.OS === 'web' && Boolean(target?.matches?.(':focus-visible')));
      props.onFocus?.(event);
    }}
    onBlur={event => { setFocused(false); props.onBlur?.(event); }}
    onHoverIn={event => { hovered.current = true; if (!disabled) animate(1.024); props.onHoverIn?.(event); }}
    onHoverOut={event => { hovered.current = false; animate(1); props.onHoverOut?.(event); }}
    onPressIn={event => { animate(0.97); props.onPressIn?.(event); }}
    onPressOut={event => { animate(hovered.current ? 1.024 : 1); props.onPressOut?.(event); }} />;
}

export function Reveal({ children, delay = 0, style, sideways = false }: {
  children: ReactNode; delay?: number; style?: StyleProp<ViewStyle>; sideways?: boolean;
}) {
  const reduced = useReducedMotion();
  const value = useRef(new Animated.Value(reduced ? 1 : 0)).current;
  useEffect(() => {
    if (reduced) { value.setValue(1); return; }
    const animation = Animated.timing(value, {
      toValue: 1, duration: 300, delay, easing: Easing.bezier(0.16, 1, 0.3, 1), useNativeDriver: Platform.OS !== 'web',
    });
    animation.start();
    return () => animation.stop();
  }, [value, delay, reduced]);

  const shift = value.interpolate({ inputRange: [0, 1], outputRange: [10, 0] });
  return <Animated.View style={[style, { opacity: value, transform: sideways ? [{ translateX: shift }] : [{ translateY: shift }] }]}>
    {children}
  </Animated.View>;
}

export function useIllustrationEntrance() {
  const reduced = useReducedMotion();
  const value = useRef(new Animated.Value(reduced ? 1 : 0)).current;
  useEffect(() => {
    if (reduced) { value.setValue(1); return; }
    const animation = Animated.spring(value, {
      toValue: 1, speed: 13, bounciness: 11, useNativeDriver: Platform.OS !== 'web',
    });
    animation.start();
    return () => animation.stop();
  }, [reduced, value]);
  return { transform: [
    { translateY: value.interpolate({ inputRange: [0, 1], outputRange: [12, 0] }) },
    { scale: value.interpolate({ inputRange: [0, 1], outputRange: [0.94, 1] }) },
  ] };
}

export function useAnimatedProgress(target: number, duration = 520, startAt = 0) {
  const reduced = useReducedMotion();
  const value = useRef(new Animated.Value(reduced ? target : startAt)).current;
  useEffect(() => {
    if (reduced) { value.setValue(target); return; }
    const animation = Animated.timing(value, {
      toValue: target, duration, easing: Easing.out(Easing.cubic), useNativeDriver: false,
    });
    animation.start();
    return () => animation.stop();
  }, [target, value, reduced, duration]);
  return value.interpolate({ inputRange: [0, 100], outputRange: ['0%', '100%'], extrapolate: 'clamp' });
}
