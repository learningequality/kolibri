export default function notFound() {
  return Object.assign(new Error('Not found'), {
    config: { method: 'get' },
    response: { status: 404 },
  });
}
