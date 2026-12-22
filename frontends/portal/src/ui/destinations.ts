// Native bundles are local. Keep synchronous first use without evaluating
// the whole set of destinations when the login screen mounts.
export const destinations = {
  get Chats() { return (require('./Chats') as typeof import('./Chats')).Chats; },
  get Calls() { return (require('./Chats') as typeof import('./Chats')).Calls; },
  get Build() { return (require('./Build') as typeof import('./Build')).Build; },
  get Approvals() { return (require('./Build') as typeof import('./Build')).Approvals; },
  get Analytics() { return (require('./Analytics') as typeof import('./Analytics')).Analytics; },
  get Store() { return (require('./Store') as typeof import('./Store')).Store; },
  get Leaderboard() { return (require('./Leaderboard') as typeof import('./Leaderboard')).Leaderboard; },
  get Record() { return (require('./Record') as typeof import('./Record')).Record; },
};
