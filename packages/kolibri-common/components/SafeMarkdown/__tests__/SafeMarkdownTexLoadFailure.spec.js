import { render } from '@testing-library/vue';
import Vue from 'vue';
import SafeMarkdown from '../index';

let mockFailedImport;
const mockImportAttempt = jest.fn();

jest.mock('../tex', () => ({
  __esModule: true,
  then(resolve, reject) {
    mockImportAttempt();
    return mockFailedImport.then(resolve, reject);
  },
}));

describe('SafeMarkdown when TeX fails to load', () => {
  beforeEach(() => {
    mockImportAttempt.mockClear();
  });
  it('ignores a TeX import rejection after the text changes', async () => {
    let rejectImport;
    mockFailedImport = new Promise((resolve, reject) => {
      rejectImport = reject;
    });
    const originalErrorHandler = Vue.config.errorHandler;
    const errorHandler = jest.fn();
    try {
      const { updateProps } = render(SafeMarkdown, { props: { text: '$x$' } });
      Vue.config.errorHandler = errorHandler;
      await updateProps({ text: 'Latest' });
      expect(mockImportAttempt).toHaveBeenCalledTimes(1);
      rejectImport(new Error('TeX unavailable'));
      await new Promise(resolve => setTimeout(resolve, 0));
      expect(errorHandler).not.toHaveBeenCalled();
    } finally {
      Vue.config.errorHandler = originalErrorHandler;
    }
  });

  it('reports a TeX import rejection for the current text and keeps the formula source', async () => {
    const importError = new Error('TeX unavailable');
    mockFailedImport = Promise.reject(importError);
    const originalErrorHandler = Vue.config.errorHandler;
    const errorHandler = jest.fn();
    try {
      const { container } = render(SafeMarkdown, { props: { text: 'Area $x^2$' } });
      Vue.config.errorHandler = errorHandler;
      await new Promise(resolve => setTimeout(resolve, 0));
      expect(errorHandler).toHaveBeenCalledTimes(1);
      expect(errorHandler.mock.calls[0][0]).toBe(importError);
      expect(container).toHaveTextContent('Area x^2');
    } finally {
      Vue.config.errorHandler = originalErrorHandler;
    }
  });
});
