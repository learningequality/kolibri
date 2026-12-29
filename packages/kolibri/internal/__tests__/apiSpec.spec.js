import { i18nReady } from 'kolibri/utils/i18n';
import apiSpec from '../apiSpec';

const readyWhileLoading = i18nReady.value;

describe('apiSpec', () => {
  it('loads every public module before translations are ready', () => {
    expect(apiSpec).toHaveProperty(['kolibri/utils/i18n']);
    expect(readyWhileLoading).toBe(false);
  });
});
