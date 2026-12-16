import { ApiError, RequestTimeout } from '../errors';
import { createQueryClient } from '../queryClient';

const retry = () => {
  const option = createQueryClient().getDefaultOptions().queries?.retry;
  if (typeof option !== 'function') throw new Error('retry should be a function');
  return option;
};

describe('what is tried again by itself', () => {
  it('does not try a read again that got no answer in time: the screen says so, with Retry', () => {
    expect(retry()(0, new RequestTimeout())).toBe(false);
  });

  it('still tries a lost connection or a server error twice more, not a refusal', () => {
    expect(retry()(0, new TypeError('Network request failed'))).toBe(true);
    expect(retry()(1, new ApiError(503, null))).toBe(true);
    expect(retry()(2, new ApiError(503, null))).toBe(false);
    expect(retry()(0, new ApiError(404, null))).toBe(false);
  });

  it("never tries a write again by itself (TanStack Query's default for mutations, kept)", () => {
    const mutations = createQueryClient().getDefaultOptions().mutations;
    expect(mutations?.retry ?? 0).toBe(0);
  });
});
