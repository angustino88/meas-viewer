/** Files that belong to a recording as its video. The server makes something of them that every browser can play. */
export const VIDEOS = ['mp4', 'm4v', 'mov', 'avi', 'mkv', 'webm', 'wmv', 'mpg', 'mpeg']
export const isVideo = (format: string) => VIDEOS.includes(format)
