import Svg, { Ellipse, Line, G } from 'react-native-svg';
import { Text } from './Typography';

export function ActivityMark({ symbol, size }: { symbol: string; size: number }) {
  if (symbol !== '🎾') return <Text style={{ fontSize: size, lineHeight: size + 4 }}>{symbol}</Text>;
  return <Svg width={size + 2} height={size + 2} viewBox="0 0 32 32" accessibilityLabel="Теннисная ракетка">
    <G rotation={37} origin="16,16">
      <Line x1="16" y1="19" x2="16" y2="30" stroke="#254A79" strokeWidth="4" strokeLinecap="round" />
      <Ellipse cx="16" cy="12" rx="8" ry="10" fill="#E2F7E7" stroke="#247645" strokeWidth="2.5" />
      {[12,16,20].map(x => <Line key={x} x1={x} y1="5" x2={x} y2="19" stroke="#638F76" />)}
      {[8,12,16].map(y => <Line key={y} x1="10" y1={y} x2="22" y2={y} stroke="#638F76" />)}
    </G>
  </Svg>;
}

