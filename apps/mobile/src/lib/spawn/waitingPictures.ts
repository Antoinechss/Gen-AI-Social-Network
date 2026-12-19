/**
 * Every picture in assets/waiting, whatever its name and however many: drop files in or take
 * them out, nothing else to change. Metro reads the folder when it bundles the app.
 */
const folder = require.context('../../../assets/waiting', false, /\.(png|jpe?g|webp)$/i);

export const WAITING_PICTURES: number[] = folder
  .keys()
  .sort()
  .map((name) => folder(name) as number);
