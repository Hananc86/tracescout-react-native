import { useEffect, useRef, useState } from 'react';
import { AppState, Button, findNodeHandle, ScrollView, StyleSheet, Text, View } from 'react-native';
import TraceScout from '@tracescout/react-native';

// Three routes, one of them never recorded. Every outcome the SDK reports is
// shown on screen, so it can be read without a debugger.
export default function App() {
  const [route, setRoute] = useState(null);
  const [log, setLog] = useState([]);
  const started = useRef(false);
  const page = useRef(null);
  const say = (name, outcome) => {
    console.log(`TSEXPO ${name}=${outcome}`);
    setLog((l) => [...l, `${name}: ${outcome}`]);
  };

  useEffect(() => {
    if (started.current) return;
    started.current = true;
    (async () => {
      say('available', String(TraceScout.isAvailable()));
      say('state', JSON.stringify(await TraceScout.state()));
      // Declared before the route can render, so it is never captured.
      say('neverRecord', await TraceScout.declareNeverRecord('private'));
      say('session', await TraceScout.startSession('home'));
      setRoute('home');
    })();
  }, []);

  // Name the view that owns this route, so its layout can be recorded. Without
  // a host the SDK records that the screen was shown, and no layout.
  useEffect(() => {
    if (route === null) return undefined;
    const host = `${route}-host`;
    const handle = findNodeHandle(page.current) ?? 0;
    let left = false;
    (async () => {
      say(`attach ${route}`, await TraceScout.hostAttached(route, host, handle));
      if (left) return;
      await TraceScout.hostReady(route, host);
      if (left) return;
      say(`snapshot ${route}`, await TraceScout.screenSnapshot(route));
    })();
    return () => {
      left = true;
      TraceScout.hostDetached(route, host);
    };
  }, [route]);

  useEffect(() => {
    const sub = AppState.addEventListener('change', (s) => {
      if (s === 'background') TraceScout.lifecycle('background');
      if (s === 'active') TraceScout.lifecycle('foreground');
    });
    return () => sub.remove();
  }, []);

  const go = async (to) => {
    const from = route;
    setRoute(to);
    say(to, await TraceScout.navigate(from, to, to, 'push'));
    say('state', JSON.stringify(await TraceScout.state()));
  };

  return (
    <View key={route} ref={page} collapsable={false} style={styles.page}>
      <Text style={styles.title}>{`route-${route}`}</Text>
      {route === 'private' ? <Text>PRIVATE-SENTINEL</Text> : null}
      <Button title="open details" onPress={() => go('details')} />
      <Button title="open private" onPress={() => go('private')} />
      <Button title="open home" onPress={() => go('home')} />
      <ScrollView>
        {log.map((line, i) => <Text key={i}>{line}</Text>)}
      </ScrollView>
    </View>
  );
}

const styles = StyleSheet.create({
  page: { flex: 1, padding: 32, paddingTop: 80, gap: 12, backgroundColor: '#fff' },
  title: { fontSize: 24 },
});
