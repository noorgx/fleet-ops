# Ansible control node for one control plane (prod or non-prod).
FROM python:3.12-slim
RUN apt-get update && apt-get install -y --no-install-recommends openssh-client && rm -rf /var/lib/apt/lists/* \
    && pip install --no-cache-dir ansible-core==2.19.4 jmespath
RUN ansible-galaxy collection install community.postgresql community.general ansible.posix
WORKDIR /ansible
ENV ANSIBLE_HOST_KEY_CHECKING=False ANSIBLE_FORCE_COLOR=1
