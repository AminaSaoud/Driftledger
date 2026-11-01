"""Réseau de neurones MLP pour la classification tabulaire."""
import torch.nn as nn


class MLP(nn.Module):
    def __init__(self, d_in: int, hidden_sizes, n_classes: int = 2):
        super().__init__()
        layers = []
        prev = d_in
        for h in hidden_sizes:
            layers += [nn.Linear(prev, h), nn.ReLU()]
            prev = h
        layers.append(nn.Linear(prev, n_classes))
        self.net = nn.Sequential(*layers)

    def forward(self, x):
        return self.net(x)