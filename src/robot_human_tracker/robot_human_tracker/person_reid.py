#!/usr/bin/env python3

import cv2
import numpy as np

import torch
import torchreid
import torch.nn.functional as F

from contextlib import nullcontext


class PersonReID:
    def __init__(self, device="cuda", fp16=True):
        self.device = (
            device if (device == "cuda" and torch.cuda.is_available()) else "cpu"
        )

        self.use_fp16 = fp16 and self.device == "cuda"

        # Load OSNet
        self.model = torchreid.models.build_model(
            name="osnet_x0_25",
            num_classes=1000,
            pretrained=True,
        )

        self.model.to(self.device)
        self.model.eval()

        # Normalization parameters
        self.mean = torch.tensor(
            [0.485, 0.456, 0.406],
            dtype=torch.float32,
            device=self.device,
        ).view(1, 3, 1, 1)

        self.std = torch.tensor(
            [0.229, 0.224, 0.225],
            dtype=torch.float32,
            device=self.device,
        ).view(1, 3, 1, 1)

        # Reuse inference mode where supported
        self.inference_context = (
            torch.inference_mode if hasattr(torch, "inference_mode") else torch.no_grad
        )

        print(
            f"[PersonReID] OSNet loaded | Device: {self.device} | FP16: {self.use_fp16}"
        )

    def _prepare_crop(self, image, bbox):
        """Crop and preprocess one person."""

        h, w = image.shape[:2]

        x1, y1, x2, y2 = map(int, bbox)

        x1 = max(0, min(x1, w - 1))
        x2 = max(0, min(x2, w))
        y1 = max(0, min(y1, h - 1))
        y2 = max(0, min(y2, h))

        if x2 <= x1 or y2 <= y1:
            return None

        crop = image[y1:y2, x1:x2]

        if crop.size == 0:
            return None

        # BGR -> RGB
        crop = cv2.cvtColor(crop, cv2.COLOR_BGR2RGB)

        # OSNet input: H=256, W=128
        crop = cv2.resize(
            crop,
            (128, 256),
            interpolation=cv2.INTER_LINEAR,
        )

        # Float32, [0, 1]
        crop = crop.astype(np.float32) / 255.0

        # HWC -> CHW
        crop = np.transpose(crop, (2, 0, 1))

        return np.ascontiguousarray(crop)

    def extract_many(self, image, boxes):
        """
        Extract embeddings for multiple bounding boxes.

        Returns:
            Tensor [N, D] or None
        """

        if image is None or not boxes:
            return None

        crops = []

        for bbox in boxes:
            crop = self._prepare_crop(image, bbox)

            if crop is not None:
                crops.append(crop)

        if not crops:
            return None

        # CPU batch tensor
        batch = np.stack(crops, axis=0)

        tensor = torch.from_numpy(batch)

        # Transfer batch to GPU once
        tensor = tensor.to(
            self.device,
            dtype=torch.float32,
            non_blocking=True,
        )

        # Normalize
        tensor = (tensor - self.mean) / self.std

        # FP16 inference on CUDA
        amp_context = (
            torch.cuda.amp.autocast(enabled=True) if self.use_fp16 else nullcontext()
        )

        with self.inference_context():
            with amp_context:
                embeddings = self.model(tensor)

            # Handle models returning tuple/list
            if isinstance(embeddings, (tuple, list)):
                embeddings = embeddings[0]

            # Keep normalized embeddings in FP32
            embeddings = embeddings.float()

            embeddings = F.normalize(
                embeddings,
                p=2,
                dim=1,
            )

        return embeddings

    def extract(self, image, bbox):
        """Compatibility method: extract one embedding."""

        embeddings = self.extract_many(image, [bbox])

        if embeddings is None:
            return None

        return embeddings[0:1]

    def similarity_many(self, target_embedding, image, boxes):
        """
        Compare target embedding against multiple bounding boxes.

        Returns:
            List of cosine similarity scores.
        """

        if target_embedding is None or not boxes:
            return []

        embeddings = self.extract_many(image, boxes)

        if embeddings is None:
            return []

        target = target_embedding.to(
            device=self.device,
            dtype=torch.float32,
        )

        target = F.normalize(target, p=2, dim=1)

        scores = torch.matmul(
            embeddings,
            target.transpose(0, 1),
        ).squeeze(1)

        return scores.detach().cpu().tolist()

    def similarity(self, target_embedding, image, bbox):
        """Compatibility method: compare one bounding box."""

        if target_embedding is None:
            return 0.0

        embedding = self.extract(image, bbox)

        if embedding is None:
            return 0.0

        target = target_embedding.to(
            device=self.device,
            dtype=torch.float32,
        )

        target = F.normalize(target, p=2, dim=1)

        score = torch.sum(
            target * embedding,
            dim=1,
        )

        return float(score.item())
