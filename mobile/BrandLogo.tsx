import { Image } from 'react-native';

const wordmark = require('./assets/brand/urui-logo.png');
const aspectRatio = 599 / 256;

export function BrandLogo({ height = 36, inverse = false }: { height?: number; inverse?: boolean }) {
  return (
    <Image source={wordmark} accessibilityRole="image" accessibilityLabel="Уруй" testID="brand-logo"
      resizeMode="contain" style={{ height, width: height * aspectRatio, tintColor: inverse ? '#FFFFFF' : undefined }} />
  );
}
