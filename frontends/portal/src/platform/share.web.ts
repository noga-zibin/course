import * as Clipboard from 'expo-clipboard';
export async function shareInvite(url: string, text?: string): Promise<'shared' | 'copied' | 'cancelled'> {
  if (typeof navigator.share === 'function') {
    try {await navigator.share({url, text}); return 'shared';}
    catch (error) {if (error instanceof Error && error.name === 'AbortError') return 'cancelled'; throw error;}
  }
  await Clipboard.setStringAsync(text ? text+"\n"+url : url);
  return 'copied';
}
