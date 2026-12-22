export type Dictionary={
  copy:Record<string,Record<string,string>>;
  messages:Record<string,Record<string,string>>;
};
export const offlineText:Dictionary={
  get copy(){return require('./ui-copy.json');},
  get messages(){return require('./ui-messages.json');},
};
