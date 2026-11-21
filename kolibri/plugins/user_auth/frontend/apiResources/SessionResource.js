import { Resource } from 'kolibri/apiResource';
import { ERROR_CONSTANTS } from 'kolibri/constants';

const OS_USER_ERRORS = [ERROR_CONSTANTS.MISSING_PASSWORD, ERROR_CONSTANTS.PASSWORD_NOT_SPECIFIED];

export default new Resource({
  name: 'session',

  /**
   * Asks for a session without credentials, which the server always refuses.
   * @returns {Promise<{username: string, facility: string}|null>} The signed-out OS user of this
   * app who must sign in with a password, or null when there is none.
   */
  async fetchOSUser() {
    try {
      await this.request({ method: 'POST', data: {} });
    } catch (error) {
      const [{ id, metadata } = {}] = error.response?.data || [];
      if (OS_USER_ERRORS.includes(id)) {
        return { username: metadata.username, facility: metadata.facility };
      }
      if (id !== ERROR_CONSTANTS.NOT_FOUND) {
        throw error;
      }
    }
    return null;
  },
});
