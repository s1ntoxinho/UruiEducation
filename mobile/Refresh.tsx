import { RefreshCw } from 'lucide-react-native';
import { useEffect, useRef } from 'react';
import type { ComponentRef, RefObject } from 'react';
import { Animated, Easing, Image, Platform, RefreshControl, ScrollView, StyleSheet, View } from 'react-native';
import type { ScrollViewProps } from 'react-native';
import Svg, { Circle } from 'react-native-svg';
import { MotionPressable, useReducedMotion } from './motion';
import { Text } from './Typography';
import { palette as c } from './theme';

type ScrollRef = ComponentRef<typeof ScrollView>;
type RefreshProps = {
  onRefresh: () => void;
  refreshing: boolean;
  refreshEnabled: boolean;
  scrollRef: RefObject<ScrollRef | null>;
};

const touchThreshold = 65;
const wheelThreshold = 104;
const wheelPause = 230;
const topTolerance = 2;

type EdgeMotion = { pull: (distance: number) => void; release: () => void; bump: () => void };

function bindWebRefresh(node: HTMLElement, run: () => void, motion: EdgeMotion) {
  const originalOverscroll = node.style.overscrollBehaviorY;
  node.style.overscrollBehaviorY = 'contain';
  let touch: { id: number; x: number; y: number; distance: number } | null = null;
  let lastWheel = -Infinity;
  let wheelDistance = 0;
  let wheelEligible = false;

  function nestedScroller(target: EventTarget | null) {
    for (let element = target instanceof Element ? target : null; element && element !== node; element = element.parentElement) {
      if (element.scrollHeight > element.clientHeight + 2 && /auto|scroll/.test(getComputedStyle(element).overflowY)) return true;
    }
    return false;
  }

  function start(event: TouchEvent) {
    cancel();
    if (node.scrollTop > topTolerance || event.touches.length !== 1 || nestedScroller(event.target)) return;
    if (event.target instanceof Element && event.target.closest('input, textarea, [contenteditable="true"]')) return;
    const finger = event.touches[0];
    touch = { id: finger.identifier, x: finger.clientX, y: finger.clientY, distance: 0 };
  }

  function move(event: TouchEvent) {
    if (!touch) return;
    const finger = event.touches[0];
    if (event.touches.length !== 1 || finger.identifier !== touch.id) {
      cancel();
      return;
    }
    const x = Math.abs(finger.clientX - touch.x);
    const y = finger.clientY - touch.y;
    if (y < -10 || (x > 15 && x > Math.abs(y))) {
      cancel();
      return;
    }
    if (y > 10 && y > x && node.scrollTop <= topTolerance) {
      touch.distance = y;
      motion.pull(y);
      if (event.cancelable) event.preventDefault();
    } else if (touch.distance > 0) {
      touch.distance = 0;
      motion.release();
    }
  }

  function end() {
    const shouldRefresh = touch && touch.distance >= touchThreshold;
    cancel();
    if (shouldRefresh) run();
  }

  function cancel() {
    if (touch?.distance) motion.release();
    touch = null;
  }

  function wheel(event: WheelEvent) {
    const time = performance.now();
    if (time - lastWheel > wheelPause) {
      wheelDistance = 0;
      wheelEligible = node.scrollTop <= topTolerance;
    }
    lastWheel = time;
    if (event.ctrlKey || event.deltaY >= 0 || node.scrollTop > topTolerance || nestedScroller(event.target)) {
      wheelEligible = false;
    }
    if (!wheelEligible || Math.abs(event.deltaX) > Math.abs(event.deltaY)) return;
    if (event.cancelable) event.preventDefault();
    if (wheelDistance === 0) motion.bump();
    const scale = event.deltaMode === 1 ? 16 : event.deltaMode === 2 ? node.clientHeight : 1;
    wheelDistance += -event.deltaY * scale;
    if (wheelDistance >= wheelThreshold) {
      wheelEligible = false;
      run();
    }
  }

  node.addEventListener('touchstart', start, { passive: true });
  node.addEventListener('touchmove', move, { passive: false });
  node.addEventListener('touchend', end);
  node.addEventListener('touchcancel', cancel);
  node.addEventListener('wheel', wheel, { passive: false });
  return () => {
    node.style.overscrollBehaviorY = originalOverscroll;
    node.removeEventListener('touchstart', start);
    node.removeEventListener('touchmove', move);
    node.removeEventListener('touchend', end);
    node.removeEventListener('touchcancel', cancel);
    node.removeEventListener('wheel', wheel);
  };
}

export function RefreshScrollView({ onRefresh, refreshing, refreshEnabled, scrollRef, ...props }: ScrollViewProps & RefreshProps) {
  const action = useRef(onRefresh);
  const edgeShift = useRef(new Animated.Value(0)).current;
  const reduced = useReducedMotion();
  action.current = onRefresh;
  useEffect(() => {
    if (Platform.OS !== 'web' || !refreshEnabled || refreshing) return;
    const node: unknown = scrollRef.current?.getScrollableNode();
    if (!(node instanceof HTMLElement)) return;

    const settle = () => Animated.spring(edgeShift, {
      toValue: 0, stiffness: 330, damping: 24, mass: 0.8, overshootClamping: true,
      useNativeDriver: false, isInteraction: false,
    });
    const unbind = bindWebRefresh(node, () => action.current(), {
      pull: distance => {
        if (reduced) return;
        edgeShift.setValue(Math.min(20, (distance - 10) * 0.28));
      },
      release: () => { if (!reduced) settle().start(); },
      bump: () => {
        if (reduced) return;
        Animated.sequence([
          Animated.timing(edgeShift, {
            toValue: 14, duration: 85, easing: Easing.out(Easing.quad), useNativeDriver: false, isInteraction: false,
          }),
          settle(),
        ]).start();
      },
    });
    return () => {
      unbind();
      edgeShift.stopAnimation();
      edgeShift.setValue(0);
    };
  }, [edgeShift, reduced, refreshEnabled, refreshing, scrollRef]);

  if (Platform.OS === 'web') {
    return <Animated.ScrollView {...props} ref={scrollRef} style={[props.style, { transform: [{ translateY: edgeShift }] }]} />;
  }
  return <ScrollView {...props} ref={scrollRef} refreshControl={refreshEnabled
    ? <RefreshControl refreshing={refreshing} onRefresh={onRefresh} tintColor={c.brand} colors={[c.brand]} />
    : undefined} />;
}

export function RefreshButton({ onPress, dark = false }: { onPress: () => void; dark?: boolean }) {
  return <MotionPressable accessibilityRole="button" accessibilityLabel="Обновить данные" onPress={onPress}
    style={[r.button, dark && r.buttonDark]}>
    <RefreshCw size={18} color={dark ? '#FFFFFF' : c.brandDark} strokeWidth={2.2} />
  </MotionPressable>;
}

const foxLoading = require('./assets/urui-wave.webp');

export function UruiLoader({ refreshing = false }: { refreshing?: boolean }) {
  const reduced = useReducedMotion();
  const spin = useRef(new Animated.Value(0)).current;
  useEffect(() => {
    spin.setValue(0);
    if (reduced) return;
    const animation = Animated.loop(Animated.timing(spin, {
      toValue: 1, duration: 1350, easing: Easing.linear, useNativeDriver: Platform.OS !== 'web', isInteraction: false,
    }));
    animation.start();
    return () => animation.stop();
  }, [spin, reduced]);

  const rotation = spin.interpolate({ inputRange: [0, 1], outputRange: ['0deg', '360deg'] });
  const message = refreshing ? 'Уруй обновляет данные' : 'Уруй готовит приложение';
  return (
    <View testID="urui-loader" accessibilityRole="progressbar" accessibilityLabel={message} accessibilityLiveRegion="polite"
      style={[r.overlay, refreshing && r.refreshOverlay]}>
      <View style={r.stage}>
        <View style={r.halo} />
        <Animated.View style={[r.ring, { transform: [{ rotate: rotation }] }]}>
          <Svg width={116} height={116} viewBox="0 0 116 116">
            <Circle cx={58} cy={58} r={53} stroke="#C7DEF9" strokeWidth={2} fill="none" />
            <Circle cx={58} cy={58} r={53} stroke="#2C72DC" strokeWidth={3} strokeLinecap="round" strokeDasharray="86 248" fill="none" />
          </Svg>
        </Animated.View>
        <View style={r.badge}><Image source={foxLoading} resizeMode="contain" accessible={false} style={r.fox} /></View>
      </View>
      <Text style={r.label}>{message}</Text>
    </View>
  );
}

const r = StyleSheet.create({
  overlay: { position: 'absolute', top: 0, right: 0, bottom: 0, left: 0, justifyContent: 'center', alignItems: 'center', zIndex: 10, backgroundColor: '#F1F7FF', gap: 16 },
  refreshOverlay: { backgroundColor: 'rgba(240, 246, 255, 0.87)' },
  stage: { width: 124, height: 124, alignItems: 'center', justifyContent: 'center' },
  halo: { position: 'absolute', width: 124, height: 124, borderRadius: 62, backgroundColor: 'rgba(222, 237, 255, 0.78)' },
  ring: { position: 'absolute' },
  badge: { width: 83, height: 83, alignItems: 'center', justifyContent: 'center', borderRadius: 27, backgroundColor: '#D4E7FF',
    borderWidth: 1, borderColor: '#99C1F5', transform: [{ rotate: '-8deg' }], boxShadow: '0 8px 25px rgba(42, 106, 196, 0.21)' },
  fox: { width: 77, height: 77, transform: [{ rotate: '8deg' }] },
  label: { color: '#325578', fontSize: 15, fontWeight: '800', letterSpacing: 0.2 },
  button: { width: 42, height: 42, borderRadius: 14, alignItems: 'center', justifyContent: 'center', backgroundColor: c.blueLight },
  buttonDark: { backgroundColor: '#2D5BA1', borderWidth: 1, borderColor: '#91B6E7' },
});
