/** A new password: 10 to 256 characters, as at sign-up (`EmailPassword` in the contract). */
export const PASSWORD_MIN = 10;
export const PASSWORD_MAX = 256;

export const isChoosablePassword = (password: string): boolean =>
  password.length >= PASSWORD_MIN && password.length <= PASSWORD_MAX;

export const PASSWORD_RULE = `${PASSWORD_MIN} to ${PASSWORD_MAX} characters.`;
