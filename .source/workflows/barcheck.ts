import { defineWorkflow, manual, pullRequest, push } from '@tanstack-source/ci'

export default defineWorkflow('barcheck', {
  on: [pullRequest(), push({ branches: ['main'] }), manual()],
}).job('offline', {
  // Official Python 3.13 Bookworm image. Tests use checked-in fixtures and mock HTTP.
  image: 'docker.io/library/python@sha256:13fd93ea124518ab0c504b2eabd13e11d22706a958c82c0091b0399f22c2f82f',
  timeoutMinutes: 5,
  egress: [],
  steps: [
    { name: 'Interpreter', run: 'python3 --version' },
    { name: 'Validation, reconciliation and catalog tests', run: 'python3 -m unittest discover -s tests -v' },
  ],
})
