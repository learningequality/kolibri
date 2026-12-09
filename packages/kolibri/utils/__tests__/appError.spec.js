import { set } from '@vueuse/core';
import heartbeat from 'kolibri/heartbeat';
import useConnection from '../../internal/useConnection';
import { error, handleError, handleApiError, clearError } from '../appError';

jest.mock('kolibri/heartbeat', () => ({
  setReloadOnReconnect: jest.fn(),
}));

jest.mock('kolibri-logging', () => ({
  getLogger: () => ({
    debug: jest.fn(),
  }),
}));

jest.mock('kolibri/utils/sanitizeError', () => jest.fn(err => err));

describe('appError', () => {
  beforeEach(() => {
    clearError();
    jest.clearAllMocks();
  });

  describe('handleError', () => {
    it('sets the error ref to the provided string', () => {
      handleError('catastrophic failure');
      expect(error.value).toBe('catastrophic failure');
    });
  });

  describe('clearError', () => {
    it('sets the error ref to null', () => {
      handleError('some error');
      clearError();
      expect(error.value).toBeNull();
    });
  });

  describe('handleApiError', () => {
    it('sets error state for plain object errors', () => {
      const apiError = { message: 'Too Bad' };
      expect(() => handleApiError({ error: apiError })).toThrow();
      expect(error.value).toMatch(/Too Bad/);
    });

    it('re-throws the original error', () => {
      const apiError = { message: 'Too Bad' };
      expect(() => handleApiError({ error: apiError })).toThrow(apiError);
    });

    it('handles Error instances with response property', () => {
      const apiError = new Error('Network fail');
      apiError.response = { status: 500, data: 'Server error' };
      expect(() => handleApiError({ error: apiError })).toThrow(apiError);
      expect(error.value).toBeTruthy();
    });

    it('handles plain Error instances without response', () => {
      const apiError = new Error('Something broke');
      expect(() => handleApiError({ error: apiError })).toThrow(apiError);
      expect(error.value).toBe('Error: Something broke');
    });

    it('sets error for disconnection error codes while still connected', () => {
      const apiError = new Error('Disconnected');
      apiError.response = { status: 0 };
      expect(() => handleApiError({ error: apiError, reloadOnReconnect: true })).toThrow(apiError);
      expect(error.value).toBeTruthy();
      expect(heartbeat.setReloadOnReconnect).not.toHaveBeenCalled();
    });

    it('does not throw when shouldThrow is false', () => {
      const apiError = { message: 'Too Bad' };
      expect(() => handleApiError({ error: apiError, shouldThrow: false })).not.toThrow();
      expect(error.value).toMatch(/Too Bad/);
    });

    describe('while disconnected', () => {
      const { connected } = useConnection();

      beforeEach(() => {
        set(connected, false);
      });

      afterEach(() => {
        set(connected, true);
      });

      it('does not set error for disconnection error codes', () => {
        const apiError = new Error('Disconnected');
        apiError.response = { status: 0 };
        handleApiError({ error: apiError, reloadOnReconnect: true });
        expect(error.value).toBeNull();
        expect(heartbeat.setReloadOnReconnect).toHaveBeenCalledWith(true);
      });

      it('does not set error for disconnection codes when shouldThrow is false', () => {
        const apiError = new Error('Disconnected');
        apiError.response = { status: 0 };
        handleApiError({ error: apiError, reloadOnReconnect: true, shouldThrow: false });
        expect(error.value).toBeNull();
        expect(heartbeat.setReloadOnReconnect).toHaveBeenCalledWith(true);
      });

      it('does not clear a pending reload when reloadOnReconnect is not passed', () => {
        const apiError = new Error('Disconnected');
        apiError.response = { status: 0 };
        handleApiError({ error: apiError });
        expect(error.value).toBeNull();
        expect(heartbeat.setReloadOnReconnect).not.toHaveBeenCalled();
      });
    });
  });
});
