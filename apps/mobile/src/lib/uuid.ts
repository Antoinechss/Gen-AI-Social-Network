/**
 * RFC 4122 version 4 UUID. Only used for client-side ids such as `view_id`
 * (idempotency keys, not secrets), so Math.random is enough here.
 */
export function uuidv4(): string {
  return 'xxxxxxxx-xxxx-4xxx-yxxx-xxxxxxxxxxxx'.replace(/[xy]/g, (c) => {
    const r = (Math.random() * 16) | 0;
    return (c === 'x' ? r : (r & 0x3) | 0x8).toString(16);
  });
}
