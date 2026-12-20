import {Platform, Share} from 'react-native';
export async function shareInvite(url: string, text?: string): Promise<'shared' | 'copied' | 'cancelled'> {
  const result = await Share.share(Platform.OS === 'ios' ? {url, message: text || ''} : {message: text ? text+'\n'+url : url});
  return result.action === Share.dismissedAction ? 'cancelled' : 'shared';
}
