import React, {Suspense, useState} from 'react';
import {ActivityIndicator} from 'react-native';
import {colors} from './components';

// Keep the loading boundary inside the destination, so opening a chat
// never suspends the board. Remounting after a failed fetch retries it.
function deferred<P extends object>(load: () => Promise<React.ComponentType<P>>) {
  function Loaded({request, props}: {request: ReturnType<typeof load>; props: P}) {
    const Screen = React.use(request);
    return <Screen {...props}/>;
  }
  return function DeferredScreen(props: P) {
    const [request] = useState(load);
    return <Suspense fallback={<ActivityIndicator size="large" color={colors.accent}/>}>
      <Loaded request={request} props={props}/>
    </Suspense>;
  };
}

export const destinations = {
  Chats: deferred(() => import('./Chats').then(module => module.Chats)),
  Calls: deferred(() => import('./Chats').then(module => module.Calls)),
  Build: deferred(() => import('./Build').then(module => module.Build)),
  Approvals: deferred(() => import('./Build').then(module => module.Approvals)),
  Analytics: deferred(() => import('./Analytics').then(module => module.Analytics)),
  Store: deferred(() => import('./Store').then(module => module.Store)),
  Leaderboard: deferred(() => import('./Leaderboard').then(module => module.Leaderboard)),
  Record: deferred(() => import('./Record').then(module => module.Record)),
};
