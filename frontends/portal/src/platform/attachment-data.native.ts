import {File} from 'expo-file-system';
import type {DraftItem} from './chat-share-types';

export async function readAttachment(item: DraftItem, limit: number) {
  const file = item.uri ? new File(item.uri) : null;
  if (!file?.size) throw new Error('This file is empty or could not be read.');
  if (file.size > limit) throw new Error('Choose attachments of 2.5 MB or less in total.');
  return {data: await file.base64(), size: file.size, mime: file.type};
}
