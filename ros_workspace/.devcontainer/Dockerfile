FROM osrf/ros:jazzy-desktop

RUN apt-get update \
    && apt-get install -y --no-install-recommends \
        python3-pip \
        python3-requests \
        python3-colcon-common-extensions \
        git \
        curl \
    && rm -rf /var/lib/apt/lists/*

# Create a non-root user for VS Code
ARG USERNAME=vscode
ARG USER_UID=1000
ARG USER_GID=$USER_UID
RUN groupadd --gid $USER_GID $USERNAME \
    && useradd --uid $USER_UID --gid $USER_GID -m $USERNAME \
    && usermod -aG sudo $USERNAME \
    && echo "$USERNAME ALL=(ALL) NOPASSWD:ALL" >> /etc/sudoers

USER $USERNAME
WORKDIR /workspaces/ros_workspace
