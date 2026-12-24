import client from 'kolibri/client';

jest.mock('kolibri/client');

describe('client mock', () => {
  it('keeps earlier calls when __setPayload changes the payload', async () => {
    await client({ url: 'first' });
    client.__setPayload({ id: 'second' });

    await expect(client({ url: 'second' })).resolves.toEqual({ data: { id: 'second' } });

    expect(client.mock.calls).toEqual([[{ url: 'first' }], [{ url: 'second' }]]);
  });
});
