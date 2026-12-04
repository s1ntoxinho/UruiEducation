import { Animated, Image } from 'react-native';
import { useIllustrationEntrance } from './motion';

const illustrations = {
  home: require('./assets/illustrations/home.png'),
  calendar: require('./assets/illustrations/calendar.png'),
  chat: require('./assets/illustrations/chat.png'),
  chatMascot: require('./assets/urui-chat.webp'),
  book: require('./assets/illustrations/book.png'),
  family: require('./assets/illustrations/family.png'),
  gift: require('./assets/illustrations/gift.png'),
  backpack: require('./assets/illustrations/backpack.png'),
  notebook: require('./assets/illustrations/notebook.png'),
  sweater: require('./assets/illustrations/sweater.png'),
  wind: require('./assets/weather/wind.png'),
  water: require('./assets/weather/water.png'),
  temperature: require('./assets/weather/temperature.png'),
};

export type IllustrationKind = keyof typeof illustrations;

type Props = {
  kind: IllustrationKind;
  size: number;
};

export function Illustration({ kind, size }: Props) {
  return <Image source={illustrations[kind]} resizeMode="contain" accessible={false} style={{ width: size, height: size }} />;
}

export function ArrivingIllustration({ kind, size }: Props) {
  const motion = useIllustrationEntrance();
  return <Animated.Image source={illustrations[kind]} resizeMode="contain" accessible={false}
    style={[{ width: size, height: size }, motion]} />;
}
