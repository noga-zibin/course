import type {DraftItem} from './chat-share-types';

export async function readAttachment(item: DraftItem, limit: number) {
  const blob = item.file ?? (item.uri ? await (await fetch(item.uri)).blob() : null);
  if (!blob?.size) throw new Error('This file is empty or could not be read.');
  if (blob.size > limit) throw new Error('Choose attachments of 2.5 MB or less in total.');
  return new Promise<{data: string; size: number; mime: string}>((resolve, reject) => {
    const reader = new FileReader();
    reader.onerror = () => reject(new Error('Could not read this attachment.'));
    reader.onload = () => resolve({
      data: String(reader.result).split(',', 2)[1], size: blob.size, mime: blob.type,
    });
    reader.readAsDataURL(blob);
  });
}
