import NotificationsRoot from 'kolibri/components/pages/NotificationsRoot';

export default {
  name: 'NotificationsRootHost',
  render: h =>
    h(NotificationsRoot, {
      props: { authorizedRole: 'registeredUser' },
      scopedSlots: { default: () => h('router-view') },
    }),
};
