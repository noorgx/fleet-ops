# A fleet host: Ubuntu 24.04 with systemd as PID 1 and sshd, managed only by Ansible over SSH.
FROM geerlingguy/docker-ubuntu2404-ansible:latest
RUN apt-get update && apt-get install -y --no-install-recommends openssh-server curl ca-certificates gnupg iproute2 iputils-ping \
    && rm -rf /var/lib/apt/lists/* /var/lib/apt/periodic/update-success-stamp \
    && touch -d 2000-01-01 /var/lib/apt/lists `# Ansible's cache_valid_time reads this mtime: force a refresh on first run` \
    && systemctl enable ssh \
    && useradd -m -s /bin/bash -G sudo ops && echo 'ops ALL=(ALL) NOPASSWD:ALL' > /etc/sudoers.d/ops \
    && sed -i 's/#PasswordAuthentication yes/PasswordAuthentication no/' /etc/ssh/sshd_config
COPY lab/keys/ops.pub /home/ops/.ssh/authorized_keys
RUN chown -R ops:ops /home/ops/.ssh && chmod 700 /home/ops/.ssh && chmod 600 /home/ops/.ssh/authorized_keys
